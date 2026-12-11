"""Load SEBI registered intermediaries into the database.

Usage:
  python -m scamchecker.ingest.sebi --csv registry.csv     # columns: reg_no,name,category
  python -m scamchecker.ingest.sebi --fetch                # scrape the SEBI listing pages
  python -m scamchecker.ingest.sebi --html page.html --category "Investment Adviser"
"""

from __future__ import annotations

import argparse
import csv
import html as htmllib
import logging
import re
from pathlib import Path
from typing import Any

import httpx

from scamchecker.ingest.common import USER_AGENT, fetch_text, guarded_replace, sources
from scamchecker.storage.db import SebiIntermediary, default_engine, init_db

log = logging.getLogger(__name__)

_REG = re.compile(r"\b(IN[AHZP]\d{9})\b")
_NAME = re.compile(r"\bName\s*:?\s*(.+?)\s*(?:Registration|Reg\.?\s*No|$)", re.I)


def _text_lines(page: str) -> list[str]:
    page = re.sub(r"(?is)<(script|style).*?</\1>", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</(div|p|tr|li|td|th|h\d)>", "\n", page)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", page))
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def parse_sebi_html(page: str, category: str) -> list[SebiIntermediary]:
    """Parse a SEBI listing page. Each record shows 'Name' then 'Registration No.' fields.

    The parser pairs every registration number with the nearest preceding 'Name' value,
    which tolerates both the card layout and plain tables.
    """
    lines = _text_lines(page)
    out: dict[str, SebiIntermediary] = {}
    last_name = ""
    for i, line in enumerate(lines):
        m = _NAME.search(line)
        if m and m.group(1).strip(" :"):
            last_name = m.group(1).strip(" :")
        elif line.lower().rstrip(" :") == "name" and i + 1 < len(lines):
            last_name = lines[i + 1].strip(" :")
        for reg in _REG.findall(line):
            if last_name and reg not in out:
                out[reg] = SebiIntermediary(reg_no=reg, name=last_name, category=category)
                last_name = ""
    return list(out.values())


def parse_sebi_csv(path: Path) -> list[SebiIntermediary]:
    rows: list[SebiIntermediary] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            reg = (r.get("reg_no") or "").strip().upper()
            if _REG.fullmatch(reg):
                rows.append(
                    SebiIntermediary(
                        reg_no=reg,
                        name=(r.get("name") or "").strip(),
                        category=(r.get("category") or "").strip(),
                    )
                )
    return rows


_TOTAL = re.compile(r"of\s+([\d,]+)\s+records", re.I)


def page_form(intm_id: int, page: int) -> dict[str, str]:
    """Form fields the SEBI listing's own pagination links POST."""
    return {
        "nextValue": str(page),
        "next": "n",
        "intmId": str(intm_id),
        "contPer": "",
        "name": "",
        "regNo": "",
        "email": "",
        "location": "",
        "exchange": "",
        "affiliate": "",
        "alp": "",
        "doDirect": str(page),
        "intmIds": "",
    }


def total_records(page: str) -> int | None:
    m = _TOTAL.search(" ".join(_text_lines(page)))
    return int(m.group(1).replace(",", "")) if m else None


def fetch_category(
    client: httpx.Client, cfg: dict[str, Any], intm_id: int, category: str
) -> list[SebiIntermediary]:
    first = fetch_text(cfg["list_url"].format(intm_id=intm_id))
    total = total_records(first)
    out = {r.reg_no: r for r in parse_sebi_html(first, category)}
    stale = 0
    for page in range(int(cfg.get("max_pages", 400))):
        if total is not None and len(out) >= total:
            break
        try:
            resp = client.post(cfg["page_url"], data=page_form(intm_id, page))
            resp.raise_for_status()
        except httpx.HTTPError as e:
            log.warning("SEBI %s page %d failed: %s", category, page, e)
            break
        new = [r for r in parse_sebi_html(resp.text, category) if r.reg_no not in out]
        if total is None:
            total = total_records(resp.text)
        if not new:
            stale += 1
            if stale >= 2:  # page 0 may repeat page 1; two empty pages in a row means done
                break
            continue
        stale = 0
        out.update({r.reg_no: r for r in new})
    log.info("SEBI %s: %d rows (site says %s)", category, len(out), total)
    return list(out.values())


def fetch_all() -> list[SebiIntermediary]:
    cfg = sources()["sebi"]
    rows: list[SebiIntermediary] = []
    headers = {"User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest"}
    with httpx.Client(timeout=60.0, headers=headers, follow_redirects=True) as client:
        for cat in cfg["categories"]:
            rows += fetch_category(client, cfg, cat["intm_id"], cat["category"])
    return rows


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--csv", type=Path)
    g.add_argument("--html", type=Path)
    g.add_argument("--fetch", action="store_true")
    ap.add_argument("--category", default="")
    args = ap.parse_args()
    if args.csv:
        rows = parse_sebi_csv(args.csv)
    elif args.html:
        rows = parse_sebi_html(args.html.read_text("utf-8"), args.category)
    else:
        rows = fetch_all()
    engine = default_engine()
    init_db(engine)
    guarded_replace(engine, SebiIntermediary, list(rows))


if __name__ == "__main__":
    main()
