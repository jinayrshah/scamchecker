from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient

from scamchecker.adapters import telegram_bot
from scamchecker.api import app
from scamchecker.core import pipeline
from scamchecker.core.models import Verdict, VerdictLevel
from scamchecker.settings import Settings


async def test_check_returns_verdict() -> None:
    v = await pipeline.check("hello")
    assert isinstance(v, Verdict)
    assert v.level in set(VerdictLevel)


def test_health() -> None:
    assert TestClient(app).get("/health").json() == {"status": "ok"}


def test_settings_defaults_without_env(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.llm_primary == "gemini"
    assert s.telegram_bot_token == ""


async def test_start_replies() -> None:
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    await telegram_bot.start(update, MagicMock())
    update.effective_message.reply_text.assert_awaited_once()
    assert "suspicious" in update.effective_message.reply_text.call_args.args[0]


def test_build_application_registers_handlers() -> None:
    app_ = telegram_bot.build_application("123456:TEST-TOKEN")
    assert len(app_.handlers[0]) >= 2
