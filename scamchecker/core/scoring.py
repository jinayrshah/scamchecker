"""Turns signals into a verdict level, score and family, using data/scoring.yaml."""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
from importlib import resources
from typing import Any

import yaml

from scamchecker.core.models import Family, Signal, VerdictLevel


@lru_cache(maxsize=1)
def scoring_config() -> dict[str, Any]:
    text = resources.files("scamchecker.data").joinpath("scoring.yaml").read_text("utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


def total_score(signals: list[Signal]) -> float:
    cfg = scoring_config()
    pos = sum(s.weight for s in signals if s.weight > 0)
    neg = sum(s.weight for s in signals if s.weight < 0)
    cap = float(cfg["negative_cap"])
    return round(pos + max(neg, cap), 3)


def decide_level(signals: list[Signal], text: str) -> VerdictLevel:
    cfg = scoring_config()
    score = total_score(signals)
    hard = [s for s in signals if s.hard and s.weight > 0]
    if score >= cfg["thresholds"]["likely_scam"] or len(hard) >= cfg["hard"]["likely_if_count"]:
        return VerdictLevel.LIKELY_SCAM
    if hard or score >= cfg["thresholds"]["suspicious"]:
        return VerdictLevel.SUSPICIOUS
    positive = any(s.weight > 0 for s in signals)
    words = len(text.split())
    says_legit = any(s.id == "llm_legitimate" for s in signals)
    if positive or says_legit or words >= cfg["not_enough"]["min_words_for_no_red_flags"]:
        return VerdictLevel.NO_RED_FLAGS
    return VerdictLevel.NOT_ENOUGH


def decide_family(signals: list[Signal]) -> Family | None:
    totals: dict[Family, float] = defaultdict(float)
    for s in signals:
        if s.weight > 0 and s.family != Family.GENERIC:
            totals[s.family] += s.weight + (2 if s.hard else 0)
    if not totals:
        return Family.GENERIC if any(s.weight > 0 for s in signals) else None
    return max(totals, key=lambda f: totals[f])


def should_call_llm(signals: list[Signal], text: str) -> bool:
    cfg = scoring_config()["llm"]
    if any(s.id == "prompt_injection" for s in signals):
        return False  # never hand a manipulation attempt to the model
    score = total_score(signals)
    if score >= cfg["skip_if_score_at_least"] and any(s.hard for s in signals):
        return False
    positive = any(s.weight > 0 for s in signals)
    return positive or len(text.split()) >= cfg["skip_if_words_below"]
