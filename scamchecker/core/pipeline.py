"""check(text) -> Verdict."""

from __future__ import annotations

from scamchecker.core import rules
from scamchecker.core.extract import extract
from scamchecker.core.models import Verdict, VerdictLevel


async def check(text: str) -> Verdict:
    """Stage 1: entities and rule signals, with an interim score-to-level mapping.

    Stage 3 replaces the mapping with core/scoring.py and data/scoring.yaml.
    """
    entities = extract(text)
    signals = rules.evaluate(text, entities)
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
        reasons=[s.reason for s in top],
        signals=signals,
        entities=entities,
    )
