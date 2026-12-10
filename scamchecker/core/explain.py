"""Builds the reply text from templates. Never free-written by the LLM."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import Any

import yaml

from scamchecker.core.models import Family, Signal, Verdict, VerdictLevel
from scamchecker.core.scoring import scoring_config


@lru_cache(maxsize=1)
def templates() -> dict[str, Any]:
    text = resources.files("scamchecker.data").joinpath("templates.yaml").read_text("utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


def pick_reasons(signals: list[Signal]) -> list[str]:
    cfg = scoring_config()["reasons"]
    positive = [s for s in signals if s.weight > 0]
    positive.sort(key=lambda s: (not s.hard, -s.weight))
    out: list[str] = []
    seen: set[str] = set()
    for s in positive:
        if s.id in seen or s.reason in out:
            continue
        seen.add(s.id)
        out.append(s.reason)
        if len(out) >= cfg["max"]:
            break
    return out


def next_steps(level: VerdictLevel, family: Family | None) -> list[str]:
    t = templates()["next_steps"]
    if level in (VerdictLevel.LIKELY_SCAM, VerdictLevel.SUSPICIOUS):
        steps = list(t.get(family.value, []) if family else []) + list(t["common"])
        return steps
    if level == VerdictLevel.NO_RED_FLAGS:
        return list(t["no_red_flags"])
    return []


def render(verdict: Verdict) -> str:
    """Plain-text reply. Adapters may add formatting."""
    t = templates()
    lv = t["levels"][verdict.level.value]
    fam_key = verdict.family.value if verdict.family else "none"
    summary = lv["summary"].format(family=t["families"].get(fam_key, "scam"))
    lines = [f"{lv['marker']} {lv['title']}", "", summary]
    if verdict.reasons and verdict.level in (VerdictLevel.LIKELY_SCAM, VerdictLevel.SUSPICIOUS):
        lines += ["", t["reasons_header"], *[f"• {r}" for r in verdict.reasons]]
    if verdict.next_steps:
        lines += ["", t["next_steps_header"], *[f"• {s}" for s in verdict.next_steps]]
    lines += ["", t["footer"]]
    return "\n".join(lines)
