"""Startup wiring: connects the core engine to storage and network lookups."""

from __future__ import annotations

import logging

from scamchecker.core import pipeline
from scamchecker.core.llm.budget import DailyBudget
from scamchecker.core.llm.router import build_router_from_settings
from scamchecker.core.lookups.runner import LookupContext
from scamchecker.settings import get_settings
from scamchecker.storage.db import SqlRegistry, default_engine, init_db

log = logging.getLogger(__name__)


def configure_engine() -> LookupContext:
    s = get_settings()
    engine = default_engine()
    init_db(engine)
    ctx = LookupContext(
        store=SqlRegistry(engine),
        network=s.network_lookups,
        safe_browsing_key=s.google_safe_browsing_api_key,
        timeout_seconds=s.lookup_timeout_seconds,
        classifier=build_router_from_settings(),
        llm_budget=DailyBudget(s.llm_daily_budget),
    )
    pipeline.configure(ctx)
    if not s.google_safe_browsing_api_key:
        log.warning("GOOGLE_SAFE_BROWSING_API_KEY not set; Safe Browsing lookups are off")
    if not ctx.classifier or not ctx.classifier.classifiers:
        log.warning("no LLM API keys set; verdicts use rules and lookups only")
    return ctx
