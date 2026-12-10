"""Load RBI-regulated lenders and digital lending apps (DLAs) into the database.

Usage:
  python -m scamchecker.ingest.rbi --csv lenders.csv   # columns: name,app_name,kind
  python -m scamchecker.ingest.rbi --html dla.html --kind dla
  python -m scamchecker.ingest.rbi --url <page with a table> --kind dla
"""

from __future__ import annotations

import argparse
import csv
import logging
from pathlib import Path

from scamchecker.ingest.common import IngestError, fetch_text, guarded_replace, html_tables
from scamchecker.storage.db import Lender, default_engine, init_db

log = logging.getLogger(__name__)

_NAME_HEADERS = (
    "regulated entity",
    "name of the re",
    "name of re",
    "entity name",
    "nbfc name",
    "name of the company",
    "company name",
    "lender",
    "name",
)
_APP_HEADERS = (
    "app name",
    "name of the app",
    "name of dla",
    "dla name",
    "digital lending app",
    "application name",
    "dla",
    "app",
)


def _pick(headers: list[str], wanted: tuple[str, ...]) -> int | None:
    low = [h.lower() for h in headers]
    for w in wanted:
        for i, h in enumerate(low):
            if w in h:
                return i
    return None


def parse_lender_table(rows: list[list[str]], kind: str) -> list[Lender]:
    """Pick the entity-name and app-name columns by header text."""
    if not rows:
        return []
    header, body = rows[0], rows[1:]
    app_i = _pick(header, _APP_HEADERS)
    name_i = _pick([h if i != app_i else "" for i, h in enumerate(header)], _NAME_HEADERS)
    if name_i is None and app_i is None:
        raise IngestError(f"no name or app column in headers {header}")
    out: list[Lender] = []
    for r in body:
        name = r[name_i].strip() if name_i is not None and name_i < len(r) else ""
        app = r[app_i].strip() if app_i is not None and app_i < len(r) else ""
        if name or app:
            out.append(Lender(name=name or app, app_name=app, kind=kind))
    return out


def parse_lender_html(page: str, kind: str) -> list[Lender]:
    best: list[Lender] = []
    for t in html_tables(page):
        try:
            rows = parse_lender_table(t, kind)
        except IngestError:
            continue
        if len(rows) > len(best):
            best = rows
    return best


def parse_lender_csv(path: Path, kind: str = "") -> list[Lender]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
    out = parse_lender_table(rows, kind or "nbfc")
    if not kind and rows and "kind" in [h.lower() for h in rows[0]]:
        ki = [h.lower() for h in rows[0]].index("kind")
        for lender, raw in zip(out, rows[1:], strict=False):
            lender.kind = raw[ki].strip() or "nbfc"
    return out


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--csv", type=Path)
    g.add_argument("--html", type=Path)
    g.add_argument("--url")
    ap.add_argument("--kind", default="")
    args = ap.parse_args()
    if args.csv:
        rows = parse_lender_csv(args.csv, args.kind)
    elif args.html:
        rows = parse_lender_html(args.html.read_text("utf-8"), args.kind or "dla")
    else:
        rows = parse_lender_html(fetch_text(args.url), args.kind or "dla")
    engine = default_engine()
    init_db(engine)
    guarded_replace(engine, Lender, list(rows))


if __name__ == "__main__":
    main()
