"""Evaluate the checker on the labelled set in scamchecker/data/eval/.

Usage:
  uv run python scripts/evaluate.py                 # rules + offline lookups only
  uv run python scripts/evaluate.py --llm           # also call the configured LLM (needs keys)
  uv run python scripts/evaluate.py --write         # also write docs/EVAL.md
  uv run python scripts/evaluate.py --file my.jsonl # evaluate another labelled file

A message counts as flagged when the verdict is Likely scam or Suspicious.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scamchecker.core import pipeline  # noqa: E402
from scamchecker.core.lookups.runner import LookupContext  # noqa: E402
from scamchecker.core.models import VerdictLevel  # noqa: E402

EVAL_DIR = ROOT / "scamchecker" / "data" / "eval"
FLAGGED = {VerdictLevel.LIKELY_SCAM, VerdictLevel.SUSPICIOUS}
LEVELS = [
    VerdictLevel.LIKELY_SCAM,
    VerdictLevel.SUSPICIOUS,
    VerdictLevel.NO_RED_FLAGS,
    VerdictLevel.NOT_ENOUGH,
]


@dataclass
class Row:
    id: str
    label: str
    family: str
    text: str
    source: str
    level: VerdictLevel | None = None
    signals: tuple[str, ...] = ()
    ms: float = 0.0


def load(files: list[Path]) -> list[Row]:
    rows: list[Row] = []
    for f in files:
        for line in f.read_text("utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                rows.append(
                    Row(
                        d["id"], d["label"], d.get("family", "none"), d["text"], d.get("source", "")
                    )
                )
    return rows


async def run(rows: list[Row], ctx: LookupContext) -> None:
    for r in rows:
        t0 = time.perf_counter()
        v = await pipeline.check(r.text, ctx)
        r.ms = (time.perf_counter() - t0) * 1000
        r.level = v.level
        r.signals = tuple(s.id for s in v.signals)


def metrics(rows: list[Row]) -> dict[str, object]:
    tp = sum(1 for r in rows if r.label == "scam" and r.level in FLAGGED)
    fn = sum(1 for r in rows if r.label == "scam" and r.level not in FLAGGED)
    fp = sum(1 for r in rows if r.label == "legit" and r.level in FLAGGED)
    tn = sum(1 for r in rows if r.label == "legit" and r.level not in FLAGGED)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    fam: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        if r.label == "scam":
            fam[r.family][1] += 1
            fam[r.family][0] += r.level in FLAGGED
    confusion: Counter[tuple[str, str]] = Counter(
        (r.label, r.level.value if r.level else "?") for r in rows
    )
    lat = sorted(r.ms for r in rows)
    p95 = lat[max(0, int(len(lat) * 0.95) - 1)] if lat else 0.0
    otp_likely = [
        r.id
        for r in rows
        if r.label == "legit" and "otp" in r.text.lower() and r.level == VerdictLevel.LIKELY_SCAM
    ]
    return {
        "n": len(rows),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "per_family": {k: (v[0], v[1]) for k, v in sorted(fam.items())},
        "confusion": confusion,
        "p50_ms": statistics.median(lat) if lat else 0.0,
        "p95_ms": p95,
        "otp_marked_likely": otp_likely,
        "misses": [r for r in rows if r.label == "scam" and r.level not in FLAGGED],
        "false_alarms": [r for r in rows if r.label == "legit" and r.level in FLAGGED],
    }


def report(m: dict[str, object], llm: bool, sources: Counter[str], title: str) -> str:
    conf = m["confusion"]
    assert isinstance(conf, Counter)
    lines = [
        f"## {title}",
        "",
        f"Mode: rules + lookups{' + LLM' if llm else ' only (no LLM, network lookups off)'}. "
        f"Messages: {m['n']} ({', '.join(f'{k}: {v}' for k, v in sources.items())}).",
        "",
        "| Metric | Value | Target |",
        "|---|---|---|",
        f"| Recall on scams | {m['recall']:.1%} ({m['tp']}/{m['tp'] + m['fn']}) | ≥ 90% |",  # type: ignore[operator]
        f"| Precision | {m['precision']:.1%} ({m['tp']}/{m['tp'] + m['fp']}) | ≥ 85% |",  # type: ignore[operator]
        f"| Legit bank OTP marked Likely scam | {len(m['otp_marked_likely'])} | 0 |",  # type: ignore[arg-type]
        f"| Latency p50 / p95 | {m['p50_ms']:.0f} ms / {m['p95_ms']:.0f} ms | p95 < 10 s |",
        "",
        "### Recall by family",
        "",
        "| Family | Flagged | Total |",
        "|---|---|---|",
    ]
    per_family = m["per_family"]
    assert isinstance(per_family, dict)
    for fam, (hit, tot) in per_family.items():
        lines.append(f"| {fam} | {hit} | {tot} |")
    lines += [
        "",
        "### Confusion matrix (label × verdict)",
        "",
        "| Label | " + " | ".join(lv.value for lv in LEVELS) + " |",
        "|---|" + "---|" * len(LEVELS),
    ]
    for label in ("scam", "legit"):
        lines.append(
            f"| {label} | " + " | ".join(str(conf[(label, lv.value)]) for lv in LEVELS) + " |"
        )
    for heading, key in (("Missed scams", "misses"), ("False alarms", "false_alarms")):
        items = m[key]
        assert isinstance(items, list)
        lines += ["", f"### {heading} ({len(items)})", ""]
        for r in items:
            lines.append(f"- `{r.id}` {r.level.value if r.level else '?'}: {r.text[:110]}")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="use the LLM configured in env")
    ap.add_argument("--write", action="store_true", help="write docs/EVAL.md")
    ap.add_argument("--file", type=Path, action="append")
    args = ap.parse_args()
    files = args.file or sorted(EVAL_DIR.glob("eval_*.jsonl")) + sorted(
        EVAL_DIR.glob("holdout_*.jsonl")
    )
    ctx = LookupContext()
    if args.llm:
        from scamchecker.core.llm.router import build_router_from_settings

        ctx.classifier = build_router_from_settings()
    sections = [f"# Evaluation ({datetime.now(UTC).date().isoformat()})", ""]
    if (ROOT / "docs" / "EVAL_NOTES.md").exists() and args.write:
        sections += [(ROOT / "docs" / "EVAL_NOTES.md").read_text("utf-8"), ""]
    for f in files:
        rows = load([f])
        asyncio.run(run(rows, ctx))
        m = metrics(rows)
        srcs = Counter(r.source or "unknown" for r in rows)
        sections.append(report(m, args.llm, srcs, f.name))
    text = "\n".join(sections)
    print(text)
    if args.write:
        (ROOT / "docs" / "EVAL.md").write_text(text, "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
