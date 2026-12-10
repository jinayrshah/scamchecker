"""Download public phishing / malware URL feeds into the BadUrl table.

Usage: python -m scamchecker.ingest.urlfeeds
OpenPhish's community feed needs no key. URLhaus needs URLHAUS_AUTH_KEY (free sign-up).
"""

from __future__ import annotations

import csv
import io
import logging
import os

from scamchecker.core.extract import normalise_url, url_host
from scamchecker.ingest.common import fetch_text, guarded_replace, sources
from scamchecker.storage.db import BadUrl, default_engine, init_db

log = logging.getLogger(__name__)


def parse_plain_feed(text: str, source: str) -> list[BadUrl]:
    out: dict[str, BadUrl] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        url = normalise_url(line)
        out[url] = BadUrl(key=url, source=source)
    return list(out.values())


def parse_urlhaus_csv(text: str) -> list[BadUrl]:
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    out: dict[str, BadUrl] = {}
    for row in csv.reader(io.StringIO("\n".join(lines))):
        # id, dateadded, url, url_status, last_online, threat, tags, urlhaus_link, reporter
        if len(row) > 2 and row[2].startswith("http"):
            url = normalise_url(row[2])
            out[url] = BadUrl(key=url, source="URLhaus")
    return list(out.values())


def collect() -> list[BadUrl]:
    cfg = sources()["url_feeds"]
    rows: dict[str, BadUrl] = {}
    try:
        for r in parse_plain_feed(fetch_text(cfg["openphish"]), "OpenPhish"):
            rows[r.key] = r
    except Exception:  # noqa: BLE001 - one feed failing should not stop the other
        log.exception("OpenPhish download failed")
    key = os.environ.get("URLHAUS_AUTH_KEY", "")
    if key:
        try:
            for r in parse_urlhaus_csv(fetch_text(cfg["urlhaus"].format(auth_key=key))):
                rows[r.key] = r
        except Exception:  # noqa: BLE001
            log.exception("URLhaus download failed")
    return list(rows.values())


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    rows = collect()
    log.info("collected %d bad URLs (%d hosts)", len(rows), len({url_host(r.key) for r in rows}))
    engine = default_engine()
    init_db(engine)
    guarded_replace(engine, BadUrl, list(rows), min_ratio=0.2)


if __name__ == "__main__":
    main()
