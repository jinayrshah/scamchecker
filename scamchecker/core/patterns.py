"""Pattern cards: the bot's knowledge base and the few-shot source for the LLM."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources

import yaml
from pydantic import BaseModel

from scamchecker.core.models import Family, Signal


class PatternCard(BaseModel):
    id: str
    family: Family
    title: str
    description: str
    phrases: list[str]
    red_flags: list[str]
    examples: list[str]


@lru_cache(maxsize=1)
def load_patterns() -> tuple[PatternCard, ...]:
    folder = resources.files("scamchecker.data").joinpath("patterns")
    cards = [
        PatternCard(**yaml.safe_load(f.read_text("utf-8")))
        for f in sorted(folder.iterdir(), key=lambda p: p.name)
        if f.name.endswith(".yaml")
    ]
    return tuple(cards)


def pattern_by_id(pid: str) -> PatternCard | None:
    return next((c for c in load_patterns() if c.id == pid), None)


def select_patterns(text: str, signals: list[Signal], k: int = 4) -> list[PatternCard]:
    """Pick the cards most relevant to a message, by phrase overlap and fired families."""
    low = text.lower()
    fams = {s.family for s in signals if s.weight > 0}
    scored: list[tuple[float, PatternCard]] = []
    for c in load_patterns():
        score = sum(1.0 for p in c.phrases if p.lower() in low)
        if c.family in fams:
            score += 0.5
        if score > 0:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored[:k]]
