"""Shared helpers for ingest jobs: fetching, HTML tables, and guarded table replacement."""

from __future__ import annotations

import logging
from functools import lru_cache
from html.parser import HTMLParser
from importlib import resources
from typing import Any

import httpx
import yaml
from sqlalchemy import Engine, delete, func
from sqlmodel import Session, SQLModel, select

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (compatible; scamchecker-ingest/0.1; +https://github.com/jinayrshah/scamchecker)"
)


class IngestError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def sources() -> dict[str, Any]:
    text = resources.files("scamchecker.data").joinpath("sources.yaml").read_text("utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


def fetch_text(url: str, timeout: float = 60.0) -> str:
    with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as c:
        resp = c.get(url, follow_redirects=True)
        resp.raise_for_status()
        return resp.text


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None and self.tables:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def html_tables(html: str) -> list[list[list[str]]]:
    p = _TableParser()
    p.feed(html)
    return [t for t in p.tables if t]


def guarded_replace(
    engine: Engine, model: type[SQLModel], rows: list[SQLModel], min_ratio: float = 0.5
) -> int:
    """Replace all rows of a table, refusing if the new data shrank suspiciously.

    A sudden drop usually means the source changed its layout, so we keep the old data and
    raise, which fails the scheduled job and alerts by e-mail from GitHub Actions.
    """
    with Session(engine) as s:
        old = int(s.exec(select(func.count()).select_from(model)).one())
        if not rows:
            raise IngestError(f"{model.__name__}: parsed 0 rows, keeping {old} existing rows")
        if old and len(rows) < old * min_ratio:
            raise IngestError(
                f"{model.__name__}: parsed {len(rows)} rows but table has {old}; "
                "refusing to replace (source layout may have changed)"
            )
        s.exec(delete(model))
        for r in rows:
            s.merge(r)
        s.commit()
    log.info("%s: replaced %d rows with %d", model.__name__, old, len(rows))
    return len(rows)
