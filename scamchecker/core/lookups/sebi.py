"""SEBI registry checks for registration numbers and adviser names."""

from __future__ import annotations

import re

from rapidfuzz import fuzz, process

from scamchecker.core.extract import entities_of
from scamchecker.core.lookups.base import RegistryStore
from scamchecker.core.lookups.config import lookup_config
from scamchecker.core.models import Entity, EntityKind, Family, Signal, SignalSource

_SEBI_CLAIM = re.compile(
    r"sebi\W+(\w+\W+){0,2}(registered|approved|certified|licensed|authori[sz]ed|reg)", re.I
)
# "Name: X" / "I am X from" / "X (SEBI registered...)" are too varied to parse reliably, so
# name-only matching looks for any registered name that appears in the text.


def check_sebi(text: str, entities: list[Entity], store: RegistryStore) -> list[Signal]:
    cfg = lookup_config()
    regs = entities_of(entities, EntityKind.SEBI_REG)
    have_data = store.sebi_count() >= cfg["min_rows"]["sebi"]
    out: list[Signal] = []

    for e in regs:
        if not have_data:
            continue  # unknown: never call a number fake when our list is empty or partial
        rec = store.sebi_by_reg(e.value)
        if rec is None:
            out.append(
                Signal(
                    id="sebi_reg_not_found",
                    family=Family.ADVISER,
                    weight=3,
                    hard=True,
                    source=SignalSource.LOOKUP,
                    reason=(
                        f"The SEBI registration number {e.value} is not in SEBI's list of "
                        "registered intermediaries."
                    ),
                )
            )
        else:
            out.append(
                Signal(
                    id="sebi_reg_found",
                    family=Family.ADVISER,
                    weight=-0.5,
                    source=SignalSource.LOOKUP,
                    reason=(
                        f"{e.value} is a real SEBI registration ({rec.category}: {rec.name}). "
                        "Scammers often copy real numbers, so check the phone number and "
                        "website match SEBI's records before paying anyone."
                    ),
                )
            )

    if not regs and have_data and _SEBI_CLAIM.search(text):
        names = {r.name: r for r in store.sebi_all()}
        match = process.extractOne(
            text,
            list(names),
            scorer=fuzz.partial_ratio,
            score_cutoff=cfg["fuzzy"]["sebi_name_min_score"],
        )
        if match is None:
            out.append(
                Signal(
                    id="sebi_claim_no_number",
                    family=Family.ADVISER,
                    weight=1.5,
                    source=SignalSource.LOOKUP,
                    reason=(
                        "It claims SEBI registration but gives no registration number, and no "
                        "registered name appears in it. Ask for the number and check it on "
                        "sebi.gov.in."
                    ),
                )
            )
    return out
