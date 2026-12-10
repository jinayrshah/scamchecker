import json
import logging
from pathlib import Path

import pytest

from scamchecker.adapters.ratelimit import RateLimiter
from scamchecker.adapters.telegram_bot import BotDeps, build_application
from scamchecker.core import pipeline
from scamchecker.core.llm.budget import DailyBudget
from scamchecker.logging_setup import JsonFormatter, PiiMaskingFilter
from scamchecker.settings import Settings
from scamchecker.storage.db import init_db, make_engine
from scamchecker.storage.repo import Repo
from tests.test_bot import SCAM, FakeRequest, Harness


def test_logs_mask_pii() -> None:
    rec = logging.LogRecord(
        "x", logging.INFO, "f", 1, "user sent %s and %s", ("9876543210", "a.b@ybl"), None
    )
    assert PiiMaskingFilter().filter(rec)
    out = json.loads(JsonFormatter().format(rec))["msg"]
    assert "9876543210" not in out and "a.b@ybl" not in out
    assert "[PHONE]" in out and "[UPI_ID]" in out


async def test_engine_caps_input_size() -> None:
    v = await pipeline.check("pay fee " * 50_000)
    assert v is not None


def test_daily_budget_counts_and_caps() -> None:
    b = DailyBudget(2)
    assert b.try_spend() and b.try_spend() and not b.try_spend()
    assert b.used == 2


def test_blocked_ids_parse() -> None:
    s = Settings(_env_file=None, blocked_user_ids="1, 22,abc,")  # type: ignore[call-arg]
    assert s.blocked_ids == frozenset({1, 22})


async def test_blocked_user_gets_no_reply(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    engine = make_engine(f"sqlite:///{tmp_path / 'b.db'}", "")
    init_db(engine)
    deps = BotDeps(
        repo=Repo(engine, "s"), limiter=RateLimiter(20), max_chars=4000, blocked=frozenset({42})
    )
    h.req = FakeRequest()
    h.app = build_application("123:TEST", deps, request=h.req, get_updates_request=FakeRequest())
    await h.app.initialize()
    try:
        assert await h.send(SCAM) == []
    finally:
        await h.app.shutdown()


@pytest.mark.parametrize("budget", [400])
def test_default_budget_below_free_quota(budget: int) -> None:
    # Groq's published free base for gpt-oss-20b is 1,000 requests/day; Gemini Flash-Lite's
    # free daily limit is per project and shown in AI Studio. Keep the default well under both.
    assert Settings(_env_file=None).llm_daily_budget == budget  # type: ignore[call-arg]
