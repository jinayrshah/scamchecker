"""Lookalike-domain detection against the official domains in data/brands.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

import yaml
from rapidfuzz.distance import Levenshtein

from scamchecker.core.extract import entities_of, registered_domain, url_host
from scamchecker.core.models import Entity, EntityKind, Family, Signal, SignalSource


@dataclass(frozen=True)
class Brand:
    name: str
    keywords: tuple[str, ...]
    domains: tuple[str, ...]

    def is_official(self, host: str) -> bool:
        return any(host == d or host.endswith("." + d) for d in self.domains)


@lru_cache(maxsize=1)
def load_brands() -> tuple[Brand, ...]:
    text = resources.files("scamchecker.data").joinpath("brands.yaml").read_text("utf-8")
    raw = yaml.safe_load(text)["brands"]
    return tuple(
        Brand(
            name=b["name"],
            keywords=tuple(k.lower() for k in b["keywords"]),
            domains=tuple(d.lower() for d in b["domains"]),
        )
        for b in raw
    )


def _all_official_hosts() -> set[str]:
    return {d for b in load_brands() for d in b.domains}


def lookalike_brand(host: str) -> Brand | None:
    """Return the brand a host pretends to be, or None if it is official or unrelated."""
    host = host.lower()
    brands = load_brands()
    if any(b.is_official(host) for b in brands):
        return None
    for b in brands:
        if any(k in host for k in b.keywords):
            return b
    # Typosquats of an official registered domain, e.g. hdfcbnak.com vs hdfcbank.com
    label = registered_domain(host).split(".")[0]
    if len(label) >= 5:
        for b in brands:
            for d in b.domains:
                off = d.split(".")[0]
                if len(off) >= 5 and off != label and Levenshtein.distance(label, off) <= 1:
                    return b
    return None


def check_brands(text: str, entities: list[Entity]) -> list[Signal]:
    out: list[Signal] = []
    seen: set[str] = set()
    for e in entities_of(entities, EntityKind.URL):
        host = url_host(e.value)
        brand = lookalike_brand(host)
        if brand and host not in seen:
            seen.add(host)
            out.append(
                Signal(
                    id="lookalike_domain",
                    family=Family.KYC,
                    weight=3,
                    hard=True,
                    source=SignalSource.LOOKUP,
                    reason=(
                        f"The link {host} looks like {brand.name} but is not one of its official "
                        f"websites ({', '.join([d for d in brand.domains if '.' in d][:2])})."
                    ),
                )
            )
    return out
