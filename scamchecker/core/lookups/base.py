"""Interfaces the lookups depend on. Storage implements them; tests use the in-memory one."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class SebiRecord:
    reg_no: str
    name: str
    category: str  # e.g. "Investment Adviser", "Research Analyst", "Stock Broker"


@dataclass(frozen=True)
class LenderRecord:
    name: str  # regulated entity (bank or NBFC)
    app_name: str = ""  # digital lending app name, if this row is a DLA
    kind: str = "nbfc"  # "nbfc", "bank" or "dla"


class RegistryStore(Protocol):
    """Read side of the registries. Methods are sync; the pipeline runs them in a thread."""

    def sebi_count(self) -> int: ...
    def sebi_by_reg(self, reg_no: str) -> SebiRecord | None: ...
    def sebi_all(self) -> list[SebiRecord]: ...
    def lender_count(self) -> int: ...
    def lenders_all(self) -> list[LenderRecord]: ...
    def bad_url_source(self, url: str, host: str) -> str | None: ...
    def report_count(self, kind: str, value: str) -> int: ...


@dataclass
class InMemoryRegistry:
    """A RegistryStore held in memory. Used in tests and when no database is configured."""

    sebi: dict[str, SebiRecord] = field(default_factory=dict)
    lenders: list[LenderRecord] = field(default_factory=list)
    bad_urls: dict[str, str] = field(default_factory=dict)  # url or host -> source
    reports: dict[tuple[str, str], int] = field(default_factory=dict)

    def sebi_count(self) -> int:
        return len(self.sebi)

    def sebi_by_reg(self, reg_no: str) -> SebiRecord | None:
        return self.sebi.get(reg_no.upper())

    def sebi_all(self) -> list[SebiRecord]:
        return list(self.sebi.values())

    def lender_count(self) -> int:
        return len(self.lenders)

    def lenders_all(self) -> list[LenderRecord]:
        return list(self.lenders)

    def bad_url_source(self, url: str, host: str) -> str | None:
        return self.bad_urls.get(url) or self.bad_urls.get(host)

    def report_count(self, kind: str, value: str) -> int:
        return self.reports.get((kind, value), 0)
