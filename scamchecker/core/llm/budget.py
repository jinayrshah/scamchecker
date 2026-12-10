"""A daily cap on LLM calls so free-tier quotas are never exceeded. In-memory, per process."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

IST = timedelta(hours=5, minutes=30)


class DailyBudget:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._day = ""
        self._used = 0

    def _today(self) -> str:
        return (datetime.now(UTC) + IST).strftime("%Y-%m-%d")

    def try_spend(self) -> bool:
        day = self._today()
        if day != self._day:
            self._day, self._used = day, 0
        if self._used >= self.limit:
            return False
        self._used += 1
        return True

    @property
    def used(self) -> int:
        return self._used
