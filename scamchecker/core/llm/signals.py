"""Converts an LLM result into a signal whose reason is built from verified quotes."""

from __future__ import annotations

from scamchecker.core.llm.base import LLMLabel, LLMResult
from scamchecker.core.models import Family, Signal, SignalSource
from scamchecker.core.patterns import pattern_by_id
from scamchecker.core.scoring import scoring_config

_FAMILIES = {f.value for f in Family}


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def llm_signal(result: LLMResult, masked_text: str) -> Signal | None:
    cfg = scoring_config()["llm"]
    if result.confidence < cfg["min_confidence"] or result.label == LLMLabel.UNCLEAR:
        return None
    weight = round(cfg["weights"][result.label.value] * result.confidence, 3)
    family = Family(result.family) if result.family in _FAMILIES else Family.GENERIC
    # Only quotes that really appear in the message are shown; the model cannot invent facts.
    verified = [
        r for r in result.reasons if r.quote.strip() and _norm(r.quote) in _norm(masked_text)
    ]
    if result.label == LLMLabel.LEGITIMATE:
        reason = "The AI check did not find a known scam pattern."
    elif verified:
        r = verified[0]
        card = pattern_by_id(r.pattern_id) if r.pattern_id else None
        quote = r.quote.strip()[:120]
        if card:
            reason = f'It says "{quote}", which matches a known pattern: {card.title.lower()}.'
        else:
            reason = f'The AI check flagged the words "{quote}" as typical of scams.'
    else:
        reason = "The AI check found this message similar to known scam messages."
    return Signal(
        id=f"llm_{result.label.value}",
        family=family,
        weight=weight,
        reason=reason,
        source=SignalSource.LLM,
    )
