import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scamchecker import api
from scamchecker.settings import get_settings
from scamchecker.storage.db import default_engine
from tests.test_bot import CHAT, SCAM, USER, FakeRequest


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'api.db'}")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TEST")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "s3cret")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://example.onrender.com")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("NETWORK_LOOKUPS", "false")
    get_settings.cache_clear()
    default_engine.cache_clear()
    req = FakeRequest()

    from scamchecker.adapters import telegram_bot

    real_build = telegram_bot.build_application

    def build(token, deps=None, **kw):  # type: ignore[no-untyped-def]
        kw.pop("request", None)
        return real_build(token, deps, request=req, get_updates_request=FakeRequest(), **kw)

    monkeypatch.setattr(telegram_bot, "build_application", build)
    yield req
    get_settings.cache_clear()
    default_engine.cache_clear()
    from scamchecker.core import pipeline
    from scamchecker.core.lookups.runner import LookupContext

    pipeline.configure(LookupContext())


def test_health_without_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    get_settings.cache_clear()
    with TestClient(api.app) as c:
        assert c.get("/health").json() == {"status": "ok"}
        assert c.post("/telegram/webhook", json={}).status_code == 503
    get_settings.cache_clear()


def test_webhook_registered_and_secret_checked(env: FakeRequest) -> None:
    with TestClient(api.app) as c:
        hooks = env.sent("setWebhook")
        assert hooks and hooks[0]["url"] == "https://example.onrender.com/telegram/webhook"
        token = api.webhook_token("s3cret")
        assert hooks[0]["secret_token"] == token
        assert re.fullmatch(r"[A-Za-z0-9_-]{1,256}", token)
        upd = {
            "update_id": 1,
            "message": {"message_id": 1, "date": 0, "chat": CHAT, "from": USER, "text": SCAM},
        }
        assert c.post("/telegram/webhook", json=upd).status_code == 403
        bad = {"X-Telegram-Bot-Api-Secret-Token": "nope"}
        assert c.post("/telegram/webhook", json=upd, headers=bad).status_code == 403
        ok = {"X-Telegram-Bot-Api-Secret-Token": token}
        assert c.post("/telegram/webhook", json=upd, headers=ok).json() == {"ok": True}
        replies = env.sent("sendMessage")
        assert replies and "Likely scam" in replies[-1]["text"]
        deep = c.get("/health/deep").json()
        assert deep["db"] == "ok" and deep["bot"] is True


def test_state_survives_restart(env: FakeRequest) -> None:
    """All state lives in the database, so a new process sees earlier reports."""
    upd = {
        "update_id": 2,
        "message": {
            "message_id": 2,
            "date": 0,
            "chat": CHAT,
            "from": USER,
            "text": "/report pay fee to scam.desk@ybl",
            "entities": [{"type": "bot_command", "offset": 0, "length": 7}],
        },
    }
    ok = {"X-Telegram-Bot-Api-Secret-Token": api.webhook_token("s3cret")}
    with TestClient(api.app) as c:
        c.post("/telegram/webhook", json=upd, headers=ok)
    with TestClient(api.app) as c:  # "restart": new lifespan, same DATABASE_URL
        from scamchecker.core import pipeline

        store = pipeline.get_context().store
        assert store.report_count("upi", "scam.desk@ybl") == 1
