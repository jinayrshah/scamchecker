"""Matches against UPI IDs, phone numbers and links that the bot's users have reported."""

from __future__ import annotations

from scamchecker.core.extract import url_host
from scamchecker.core.lookups.base import RegistryStore
from scamchecker.core.lookups.config import lookup_config
from scamchecker.core.models import Entity, EntityKind, Family, Signal, SignalSource

_KINDS = {EntityKind.UPI: "UPI ID", EntityKind.PHONE: "phone number", EntityKind.URL: "link"}


def check_reported(entities: list[Entity], store: RegistryStore) -> list[Signal]:
    cfg = lookup_config()["reported"]
    out: list[Signal] = []
    for e in entities:
        if e.kind not in _KINDS:
            continue
        n = store.report_count(e.kind.value, e.value)
        if e.kind == EntityKind.URL:
            n = max(n, store.report_count("host", url_host(e.value)))
        if n >= cfg["soft_after"]:
            hard = n >= cfg["hard_after"]
            out.append(
                Signal(
                    id="reported_by_users",
                    family=Family.UPI if e.kind == EntityKind.UPI else Family.GENERIC,
                    weight=3 if hard else 1.5,
                    hard=hard,
                    source=SignalSource.LOOKUP,
                    reason=(
                        f"This {_KINDS[e.kind]} has been reported as a scam by "
                        f"{n} other user{'s' if n != 1 else ''}."
                    ),
                )
            )
    return out
