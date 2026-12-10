"""Telegram adapter: a thin layer over core.pipeline."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from scamchecker.core import pipeline
from scamchecker.settings import get_settings
from scamchecker.wiring import configure_engine

log = logging.getLogger(__name__)

START_TEXT = (
    "Hi! Forward me any suspicious message, link, UPI ID, phone number or "
    "investment tip and I'll tell you if it shows signs of a scam."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        await update.effective_message.reply_text(START_TEXT)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if msg is None or not msg.text:
        return
    verdict = await pipeline.check(msg.text)
    await msg.reply_text(f"Verdict: {verdict.level.value}\n" + "\n".join(verdict.reasons))


def build_application(token: str) -> Application:  # type: ignore[type-arg]
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    token = get_settings().telegram_bot_token
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set. Get one from @BotFather.")
    configure_engine()
    build_application(token).run_polling()


if __name__ == "__main__":
    main()
