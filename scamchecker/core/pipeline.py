"""check(text) -> Verdict: extract, rules, lookups, LLM if needed, score, explain."""

from __future__ import annotations

import logging
import time

from scamchecker.core import explain, rules, scoring
from scamchecker.core.extract import extract
from scamchecker.core.llm.prompt import SYSTEM_PROMPT, build_user_prompt
from scamchecker.core.llm.signals import llm_signal
from scamchecker.core.lookups.runner import LookupContext, run_lookups
from scamchecker.core.models import Verdict
from scamchecker.core.patterns import select_patterns

log = logging.getLogger(__name__)

EngineContext = LookupContext
_context = LookupContext()
MAX_TEXT_CHARS = 10_000  # hard cap inside the engine; adapters apply their own smaller limit


def configure(context: LookupContext) -> None:
    """Called once at startup by an adapter to plug in storage, network lookups and the LLM."""
    global _context
    _context = context


def get_context() -> LookupContext:
    return _context


async def check(text: str, context: LookupContext | None = None) -> Verdict:
    ctx = context or _context
    text = text[:MAX_TEXT_CHARS]
    started = time.monotonic()
    entities = extract(text)
    signals = rules.evaluate(text, entities)
    signals += await run_lookups(text, entities, ctx)

    llm_used = False
    if ctx.classifier is not None and scoring.should_call_llm(signals, text):
        if ctx.llm_budget.try_spend():
            cards = select_patterns(text, signals)
            prompt, masked = build_user_prompt(text, entities, signals, cards)
            result = await ctx.classifier.classify(SYSTEM_PROMPT, prompt)
            if result is not None:
                llm_used = True
                sig = llm_signal(result, masked)
                if sig is not None:
                    signals.append(sig)
        else:
            log.warning("daily LLM budget used up; answering from rules and lookups only")

    level = scoring.decide_level(signals, text)
    family = scoring.decide_family(signals)
    verdict = Verdict(
        level=level,
        family=family,
        score=scoring.total_score(signals),
        reasons=explain.pick_reasons(signals),
        next_steps=explain.next_steps(level, family),
        signals=signals,
        entities=entities,
        llm_used=llm_used,
    )
    log.info(
        "check done level=%s score=%.2f signals=%d llm=%s ms=%d",
        level.value,
        verdict.score,
        len(signals),
        llm_used,
        int((time.monotonic() - started) * 1000),
    )
    return verdict
