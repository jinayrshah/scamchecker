"""check(text) -> Verdict."""

from __future__ import annotations

from scamchecker.core import rules
from scamchecker.core.extract import extract
from scamchecker.core.lookups.runner import LookupContext, run_lookups
from scamchecker.core.models import Verdict, VerdictLevel

_context = LookupContext()


def configure(context: LookupContext) -> None:
    """Called once at startup by an adapter to plug in storage and network lookups."""
    global _context
    _context = context


def get_context() -> LookupContext:
    return _context


async def check(text: str, context: LookupContext | None = None) -> Verdict:
    """Entities, rule signals and lookup signals, with an interim score-to-level mapping.

    Stage 3 replaces the mapping with core/scoring.py and data/scoring.yaml.
    """
    ctx = context or _context
    entities = extract(text)
    signals = rules.evaluate(text, entities)
    signals += await run_lookups(text, entities, ctx)
    score = sum(s.weight for s in signals)
    if score >= 4:
        level = VerdictLevel.LIKELY_SCAM
    elif score >= 1.5 or any(s.hard for s in signals):
        level = VerdictLevel.SUSPICIOUS
    elif entities or len(text.split()) >= 5:
        level = VerdictLevel.NO_RED_FLAGS
    else:
        level = VerdictLevel.NOT_ENOUGH
    top = sorted(signals, key=lambda s: s.weight, reverse=True)[:4]
    return Verdict(
        level=level,
        score=score,
        reasons=[s.reason for s in top if s.weight > 0],
        signals=signals,
        entities=entities,
    )
