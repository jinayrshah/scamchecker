"""Startup wiring: connects the core engine to storage and network lookups."""

from __future__ import annotations

import logging

from scamchecker.core import pipeline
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
        network=True,
        safe_browsing_key=s.google_safe_browsing_api_key,
        timeout_seconds=s.lookup_timeout_seconds,
    )
    pipeline.configure(ctx)
    if not s.google_safe_browsing_api_key:
        log.warning("GOOGLE_SAFE_BROWSING_API_KEY not set; Safe Browsing lookups are off")
    return ctx
