"""Regression guard on the synthetic evaluation sets (not a substitute for real data)."""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import evaluate  # noqa: E402

from scamchecker.core.lookups.runner import LookupContext  # noqa: E402


def _metrics(name: str) -> dict[str, object]:
    rows = evaluate.load([evaluate.EVAL_DIR / name])
    asyncio.run(evaluate.run(rows, LookupContext()))
    return evaluate.metrics(rows)


def test_tuning_set_meets_targets() -> None:
    m = _metrics("eval_v1.jsonl")
    assert m["n"] == 150
    assert m["recall"] >= 0.90  # type: ignore[operator]
    assert m["precision"] >= 0.85  # type: ignore[operator]
    assert m["otp_marked_likely"] == []
    assert m["p95_ms"] < 10_000  # type: ignore[operator]


def test_holdout_no_regression_and_no_otp_likely() -> None:
    m = _metrics("holdout_v1.jsonl")
    assert m["otp_marked_likely"] == []
    assert m["recall"] >= 0.70  # rules-only baseline on 2026-12-10 was 73.3%
    assert m["precision"] >= 0.85  # type: ignore[operator]
