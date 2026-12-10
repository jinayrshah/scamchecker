"""RBI lender and digital lending app checks."""

from __future__ import annotations

import re

from rapidfuzz import fuzz, process

from scamchecker.core.extract import entities_of
from scamchecker.core.lookups.base import RegistryStore
from scamchecker.core.lookups.config import lookup_config
from scamchecker.core.models import Entity, EntityKind, Family, Signal, SignalSource

_LOAN_CONTEXT = re.compile(r"\b(loan|lone|lend|lender|credit|emi|karz|ऋण|लोन)\b", re.I)


def check_lenders(text: str, entities: list[Entity], store: RegistryStore) -> list[Signal]:
    cfg = lookup_config()
    if not _LOAN_CONTEXT.search(text):
        return []
    apps = [e.value for e in entities_of(entities, EntityKind.APP_NAME)]
    if not apps or store.lender_count() < cfg["min_rows"]["lenders"]:
        return []
    lenders = store.lenders_all()
    choices = {}
    for rec in lenders:
        if rec.app_name:
            choices[rec.app_name] = rec
        choices.setdefault(rec.name, rec)
    out: list[Signal] = []
    for app in apps:
        match = process.extractOne(
            app,
            list(choices),
            scorer=fuzz.token_set_ratio,
            score_cutoff=cfg["fuzzy"]["lender_min_score"],
        )
        if match is None:
            out.append(
                Signal(
                    id="loan_app_not_registered",
                    family=Family.LOAN_APP,
                    weight=2,
                    source=SignalSource.LOOKUP,
                    reason=(
                        f'"{app}" is not in RBI\'s list of digital lending apps or regulated '
                        "lenders. Illegal loan apps are not on this list."
                    ),
                )
            )
        else:
            rec = choices[match[0]]
            out.append(
                Signal(
                    id="loan_app_registered",
                    family=Family.LOAN_APP,
                    weight=-0.5,
                    source=SignalSource.LOOKUP,
                    reason=(
                        f'"{app}" matches an app or lender on RBI\'s list ({rec.name}). Copycat '
                        "apps use similar names, so install only from the lender's own website "
                        "or Play Store listing."
                    ),
                )
            )
    return out
