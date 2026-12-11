"""Screenshot evaluation: render labelled messages as chat screenshots, read them back with
OCR, and compare the verdicts with the same messages checked as text.

Usage:
  uv run python scripts/evaluate_images.py                       # all eval sets, rules only
  uv run python scripts/evaluate_images.py --write               # also write docs/EVAL_IMAGES.md

The screenshots are synthetic (rendered here). Messages in Devanagari are skipped because
no Devanagari font is bundled. Real screenshots, when collected, go in
scamchecker/data/eval/images/ with a labels.jsonl next to them.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from render_screenshot import render  # noqa: E402

from scamchecker.core import pipeline, vision  # noqa: E402
from scamchecker.core.lookups.runner import LookupContext  # noqa: E402
from scamchecker.core.models import VerdictLevel  # noqa: E402

FLAGGED = {VerdictLevel.LIKELY_SCAM, VerdictLevel.SUSPICIOUS}
SETS = ["seed_scams.jsonl", "eval_v1.jsonl", "holdout_v1.jsonl", "public_patterns_v1.jsonl"]
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    pipeline.configure(LookupContext())
    rows = []
    for name in SETS:
        for line in (ROOT / "scamchecker/data/eval" / name).read_text("utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if not DEVANAGARI.search(r["text"]):
                    rows.append(r)
    out = []
    started = time.monotonic()
    for i, r in enumerate(rows):
        text_v = await pipeline.check(r["text"])
        img = vision.read_image(render(r["text"], dark=i % 3 == 0))
        img_v = await pipeline.check(img.text)
        out.append((r, text_v.level in FLAGGED, img_v.level in FLAGGED))
    secs = (time.monotonic() - started) / max(1, len(rows))

    def stats(label: str, col: int) -> tuple[int, int]:
        sel = [o for o in out if o[0]["label"] == label]
        return sum(1 for o in sel if o[col]), len(sel)

    ts, n_s = stats("scam", 1)
    is_, _ = stats("scam", 2)
    tl, n_l = stats("legit", 1)
    il, _ = stats("legit", 2)
    lost = [o[0] for o in out if o[0]["label"] == "scam" and o[1] and not o[2]]
    lines = [
        "# Screenshot evaluation (synthetic screenshots, rules and offline lookups only)",
        "",
        f"Messages: {len(out)} ({n_s} scam, {n_l} genuine); Devanagari-script messages skipped.",
        f"Every third screenshot is dark mode. Average OCR + check time: {secs:.2f}s.",
        "",
        "| | As text | As screenshot |",
        "|---|---|---|",
        f"| Scams flagged (recall) | {ts}/{n_s} ({ts / n_s:.1%}) | {is_}/{n_s} ({is_ / n_s:.1%}) |",
        f"| Genuine flagged (false alarms) | {tl}/{n_l} | {il}/{n_l} |",
        "",
        f"Scams caught as text but missed as screenshot: {len(lost)}",
        *[f"- `{r['id']}`: {r['text'][:100]}" for r in lost],
    ]
    report = "\n".join(lines) + "\n"
    print(report)
    if args.write:
        (ROOT / "docs" / "EVAL_IMAGES.md").write_text(report, "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
