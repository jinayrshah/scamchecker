"""FastAPI app: Telegram webhook endpoint and health check (production entry point).

On Render, RENDER_EXTERNAL_URL is set automatically; with TELEGRAM_BOT_TOKEN and
TELEGRAM_WEBHOOK_SECRET set, the app registers its own webhook at startup.
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from sqlalchemy import text
from telegram import Update
from telegram.ext import Application

from scamchecker.settings import get_settings

log = logging.getLogger(__name__)

WEBHOOK_PATH = "/telegram/webhook"


def _init_sentry() -> None:
    dsn = get_settings().sentry_dsn
    if not dsn:
        return
    import sentry_sdk

    sentry_sdk.init(dsn=dsn, traces_sample_rate=0.0)  # PII off by default
    log.info("Sentry enabled")


def webhook_token(secret: str) -> str:
    """Telegram allows only A-Z a-z 0-9 _ - in secret_token; Render's generated values may not
    fit. Derive a safe token from whatever secret is configured."""
    if not secret:
        return ""
    import hashlib

    return hashlib.sha256(secret.encode()).hexdigest()


def webhook_url() -> str:
    s = get_settings()
    base = (s.public_url or s.render_external_url).rstrip("/")
    return f"{base}{WEBHOOK_PATH}" if base else ""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from scamchecker.logging_setup import setup_logging

    setup_logging()
    _init_sentry()
    s = get_settings()
    tg: Application | None = None  # type: ignore[type-arg]
    if s.telegram_bot_token:
        from scamchecker.adapters.telegram_bot import build_application, make_deps

        tg = build_application(s.telegram_bot_token, make_deps(), updater=None)
        await tg.initialize()
        await tg.start()
        url = webhook_url()
        if url and s.telegram_webhook_secret:
            await tg.bot.set_webhook(
                url,
                secret_token=webhook_token(s.telegram_webhook_secret),
                allowed_updates=["message", "edited_message", "callback_query"],
                drop_pending_updates=False,
            )
            log.info("webhook set")
        else:
            log.warning("no public URL or TELEGRAM_WEBHOOK_SECRET; webhook not registered")
    else:
        log.warning("TELEGRAM_BOT_TOKEN not set; serving health check only")
    app.state.tg = tg
    try:
        yield
    finally:
        if tg is not None:
            await tg.stop()
            await tg.shutdown()


app = FastAPI(title="Scam Checker", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/deep")
async def health_deep() -> dict[str, Any]:
    from scamchecker.storage.db import default_engine

    db = "ok"
    try:
        with default_engine().connect() as conn:
            conn.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        db = "error"
    return {
        "status": "ok" if db == "ok" else "degraded",
        "db": db,
        "bot": bool(getattr(app.state, "tg", None)),
    }


@app.post(WEBHOOK_PATH)
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, bool]:
    s = get_settings()
    tg = getattr(request.app.state, "tg", None)
    if tg is None:
        raise HTTPException(status_code=503, detail="bot not configured")
    expected = webhook_token(s.telegram_webhook_secret)
    if not expected or not hmac.compare_digest(x_telegram_bot_api_secret_token or "", expected):
        raise HTTPException(status_code=403, detail="bad secret")
    data = await request.json()
    update = Update.de_json(data, tg.bot)
    await tg.process_update(update)
    return {"ok": True}
