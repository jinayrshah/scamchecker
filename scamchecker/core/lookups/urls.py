"""URL reputation: shortener expansion, Safe Browsing, domain age and known-bad URL feeds.

Every network call has a timeout and fails soft (returns nothing). Results are cached.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

import httpx

from scamchecker.core.extract import (
    SHORTENER_DOMAINS,
    entities_of,
    normalise_url,
    registered_domain,
    url_host,
)
from scamchecker.core.lookups.base import RegistryStore
from scamchecker.core.lookups.cache import TTLCache
from scamchecker.core.lookups.config import lookup_config
from scamchecker.core.models import Entity, EntityKind, Family, Signal, SignalSource

log = logging.getLogger(__name__)

SAFE_BROWSING_URL = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
RDAP_URL = "https://rdap.org/domain/{domain}"

_cache = TTLCache(lookup_config()["cache_ttl_seconds"])


async def expand_url(client: httpx.AsyncClient, url: str) -> str:
    """Follow redirects of a shortened link without downloading the page body."""
    hit, val = _cache.get("expand:" + url)
    if hit:
        return str(val)
    try:
        resp = await client.head(url, follow_redirects=True)
        final = str(resp.url)
    except httpx.HTTPError:
        return url
    _cache.set("expand:" + url, final)
    return final


async def safe_browsing(client: httpx.AsyncClient, api_key: str, urls: list[str]) -> set[str]:
    """Return the subset of urls Google Safe Browsing flags. Empty on any error."""
    if not api_key or not urls:
        return set()
    body = {
        "client": {"clientId": "scamchecker", "clientVersion": "0.1"},
        "threatInfo": {
            "threatTypes": [
                "MALWARE",
                "SOCIAL_ENGINEERING",
                "UNWANTED_SOFTWARE",
                "POTENTIALLY_HARMFUL_APPLICATION",
            ],
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": u} for u in urls],
        },
    }
    try:
        resp = await client.post(SAFE_BROWSING_URL, params={"key": api_key}, json=body)
        resp.raise_for_status()
        matches = resp.json().get("matches", [])
    except (httpx.HTTPError, ValueError):
        log.warning("safe browsing lookup failed")
        return set()
    return {m["threat"]["url"] for m in matches if "threat" in m}


async def domain_age_days(client: httpx.AsyncClient, domain: str) -> int | None:
    """Days since the domain was registered, from RDAP. None when unknown."""
    hit, val = _cache.get("age:" + domain)
    if hit:
        return val if val is None else int(val)
    try:
        resp = await client.get(RDAP_URL.format(domain=domain), follow_redirects=True)
        if resp.status_code != 200:
            return None
        events = resp.json().get("events", [])
    except (httpx.HTTPError, ValueError):
        return None
    age: int | None = None
    for ev in events:
        if ev.get("eventAction") == "registration" and ev.get("eventDate"):
            try:
                created = datetime.fromisoformat(ev["eventDate"].replace("Z", "+00:00"))
            except ValueError:
                continue
            age = (datetime.now(UTC) - created).days
    _cache.set("age:" + domain, age)
    return age


async def check_urls(
    entities: list[Entity],
    store: RegistryStore,
    client: httpx.AsyncClient,
    safe_browsing_key: str = "",
) -> list[Signal]:
    urls = [e.value for e in entities_of(entities, EntityKind.URL)]
    if not urls:
        return []
    cfg = lookup_config()

    # Expand shorteners so the real destination is checked too.
    expanded: dict[str, str] = {}
    short = [u for u in urls if url_host(u) in SHORTENER_DOMAINS]
    if short:
        finals = await asyncio.gather(*(expand_url(client, u) for u in short))
        expanded = {u: normalise_url(f) for u, f in zip(short, finals, strict=True) if f != u}
    all_urls = list(dict.fromkeys(urls + list(expanded.values())))

    out: list[Signal] = []
    for src, final in expanded.items():
        out.append(
            Signal(
                id="short_link_destination",
                weight=0,
                source=SignalSource.LOOKUP,
                reason=f"The short link {url_host(src)} leads to {url_host(final)}.",
            )
        )

    domains = list(
        dict.fromkeys(
            registered_domain(url_host(u))
            for u in all_urls
            if url_host(u) not in SHORTENER_DOMAINS and not url_host(u).replace(".", "").isdigit()
        )
    )
    sb_hits, ages = await asyncio.gather(
        safe_browsing(client, safe_browsing_key, all_urls),
        asyncio.gather(*(domain_age_days(client, d) for d in domains)),
    )

    for u in sorted(sb_hits):
        out.append(
            Signal(
                id="safe_browsing_hit",
                weight=4,
                hard=True,
                source=SignalSource.LOOKUP,
                reason=f"Google Safe Browsing lists {url_host(u)} as a phishing or malware site.",
            )
        )

    for u in all_urls:
        bad_src = store.bad_url_source(u, url_host(u))
        if bad_src:
            out.append(
                Signal(
                    id="known_bad_url",
                    weight=4,
                    hard=True,
                    source=SignalSource.LOOKUP,
                    reason=(
                        f"{url_host(u)} is on a public list of phishing or malware links "
                        f"({bad_src})."
                    ),
                )
            )

    very_new, new = cfg["domain_age_days"]["very_new"], cfg["domain_age_days"]["new"]
    for d, age in zip(domains, ages, strict=True):
        if age is None:
            continue
        if age < very_new:
            out.append(
                Signal(
                    id="domain_very_new",
                    family=Family.GENERIC,
                    weight=2.5,
                    source=SignalSource.LOOKUP,
                    reason=f"The website {d} was registered only {age} days ago.",
                )
            )
        elif age < new:
            out.append(
                Signal(
                    id="domain_new",
                    weight=1,
                    source=SignalSource.LOOKUP,
                    reason=f"The website {d} is less than 6 months old ({age} days).",
                )
            )
    return out


def clear_cache() -> None:
    _cache.clear()
