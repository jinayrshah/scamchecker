"""Deterministic rule signals loaded from data/rules.yaml."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

import yaml

from scamchecker.core.extract import (
    KNOWN_APPS,
    SHORTENER_DOMAINS,
    entities_of,
    normalise_text,
    url_host,
)
from scamchecker.core.models import Entity, EntityKind, Family, Signal, SignalSource

SUSPICIOUS_TLDS = frozenset(
    {
        "xyz",
        "top",
        "tk",
        "ml",
        "ga",
        "cf",
        "gq",
        "icu",
        "buzz",
        "click",
        "link",
        "vip",
        "cyou",
        "sbs",
        "cfd",
        "lat",
        "rest",
        "monster",
        "quest",
        "bond",
        "work",
        "fun",
        "pw",
        "loan",
        "win",
        "bid",
        "men",
        "date",
        "racing",
        "review",
        "country",
        "stream",
        "gdn",
        "mom",
        "support",
        "help",
        "live",
        "online",
        "site",
        "shop",
        "store",
        "club",
    }
)
REMOTE_ACCESS_APPS = frozenset(a.lower() for a in KNOWN_APPS if a not in {"Remote Desktop"})
LARGE_AMOUNT_RUPEES = 25_000

# Thresholds above which a stated return is implausible for a legitimate product.
_RETURN_LIMITS = (
    (re.compile(r"daily|per day|a day|every day|yesterday|today|roz|rozana|रोज"), 0.5),
    (re.compile(r"week"), 1.0),
    (re.compile(r"month|p\.?m|mahin|महीने|माह"), 3.0),
    (re.compile(r"annum|p\.?a|year|annual"), 25.0),
    (re.compile(r"in \d+ (day|week)"), 5.0),
    (re.compile(r"in \d+ month"), 10.0),
)


def _urls(entities: list[Entity]) -> list[str]:
    return [e.value for e in entities_of(entities, EntityKind.URL)]


def _is_ip_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def is_high_return(value: str) -> bool:
    """True for return claims like '3% daily', '30% monthly', 'double your money'."""
    v = value.lower()
    m = re.match(r"(\d+(?:\.\d+)?)%\s*(.*)", v)
    if not m:
        return True  # multiplier phrases: double, 2x, triple
    pct, period = float(m.group(1)), m.group(2)
    if not period:
        return pct >= 20
    for pat, limit in _RETURN_LIMITS:
        if pat.search(period):
            return pct > limit
    return pct >= 20


EntityPredicate = Callable[[list[Entity]], bool]

PREDICATES: dict[str, EntityPredicate] = {
    "any_url": lambda es: bool(_urls(es)),
    "shortener_url": lambda es: any(url_host(u) in SHORTENER_DOMAINS for u in _urls(es)),
    "ip_url": lambda es: any(_is_ip_host(url_host(u)) for u in _urls(es)),
    "suspicious_tld_url": lambda es: any(
        url_host(u).rsplit(".", 1)[-1] in SUSPICIOUS_TLDS for u in _urls(es)
    ),
    "punycode_url": lambda es: any("xn--" in url_host(u) for u in _urls(es)),
    "remote_access_app": lambda es: any(
        e.value.lower() in REMOTE_ACCESS_APPS for e in entities_of(es, EntityKind.APP_NAME)
    ),
    "high_return": lambda es: any(
        is_high_return(e.value) for e in entities_of(es, EntityKind.RETURN_CLAIM)
    ),
    "upi_present": lambda es: bool(entities_of(es, EntityKind.UPI)),
    "mobile_present": lambda es: any(
        e.value.startswith("+91") for e in entities_of(es, EntityKind.PHONE)
    ),
    "large_amount": lambda es: any(
        int(e.value) >= LARGE_AMOUNT_RUPEES for e in entities_of(es, EntityKind.AMOUNT)
    ),
}


@dataclass(frozen=True)
class Rule:
    id: str
    family: Family
    weight: float
    reason: str
    hard: bool = False
    any: tuple[re.Pattern[str], ...] = ()
    all: tuple[tuple[re.Pattern[str], ...], ...] = ()
    unless: tuple[re.Pattern[str], ...] = ()
    entity: str | None = None
    examples_fire: tuple[str, ...] = field(default=(), compare=False)
    examples_no_fire: tuple[str, ...] = field(default=(), compare=False)

    def matches(self, text: str, entities: list[Entity]) -> bool:
        if self.any and not any(p.search(text) for p in self.any):
            return False
        if self.all and not all(any(p.search(text) for p in grp) for grp in self.all):
            return False
        if self.entity and not PREDICATES[self.entity](entities):
            return False
        return not any(p.search(text) for p in self.unless)

    def signal(self) -> Signal:
        return Signal(
            id=self.id,
            family=self.family,
            weight=self.weight,
            reason=self.reason,
            source=SignalSource.RULE,
            hard=self.hard,
        )


def _compile(patterns: list[str]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(p, re.I) for p in patterns)


def parse_rules(raw: dict[str, object]) -> list[Rule]:
    out: list[Rule] = []
    seen: set[str] = set()
    items = raw.get("rules")
    if not isinstance(items, list):
        raise ValueError("rules.yaml must have a top-level 'rules' list")
    for r in items:
        rid = r["id"]
        if rid in seen:
            raise ValueError(f"duplicate rule id {rid}")
        seen.add(rid)
        if not (r.get("any") or r.get("all") or r.get("entity")):
            raise ValueError(f"rule {rid} has no condition")
        if r.get("entity") and r["entity"] not in PREDICATES:
            raise ValueError(f"rule {rid} uses unknown entity predicate {r['entity']}")
        ex = r.get("examples") or {}
        out.append(
            Rule(
                id=rid,
                family=Family(r.get("family", "generic")),
                weight=float(r["weight"]),
                reason=r["reason"].strip(),
                hard=bool(r.get("hard", False)),
                any=_compile(r.get("any", [])),
                all=tuple(_compile(g) for g in r.get("all", [])),
                unless=_compile(r.get("unless", [])),
                entity=r.get("entity"),
                examples_fire=tuple(ex.get("fire", [])),
                examples_no_fire=tuple(ex.get("no_fire", [])),
            )
        )
    return out


@lru_cache(maxsize=1)
def load_rules() -> tuple[Rule, ...]:
    text = resources.files("scamchecker.data").joinpath("rules.yaml").read_text("utf-8")
    return tuple(parse_rules(yaml.safe_load(text)))


def evaluate(text: str, entities: list[Entity]) -> list[Signal]:
    """Run every rule over the text and return the signals that fired."""
    t = normalise_text(text)
    return [r.signal() for r in load_rules() if r.matches(t, entities)]
