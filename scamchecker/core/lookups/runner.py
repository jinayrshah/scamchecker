"""Runs every lookup concurrently with a timeout. Any failure becomes 'unknown' (no signal)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx

from scamchecker.core.llm.budget import DailyBudget
from scamchecker.core.llm.router import ClassifierRouter
from scamchecker.core.lookups.base import InMemoryRegistry, RegistryStore
from scamchecker.core.lookups.brands import check_brands
from scamchecker.core.lookups.rbi import check_lenders
from scamchecker.core.lookups.reported import check_reported
from scamchecker.core.lookups.sebi import check_sebi
from scamchecker.core.lookups.urls import check_urls
from scamchecker.core.models import Entity, Signal

log = logging.getLogger(__name__)


@dataclass
class LookupContext:
    store: RegistryStore = field(default_factory=InMemoryRegistry)
    network: bool = False  # live URL lookups; off by default so tests never touch the network
    safe_browsing_key: str = ""
    timeout_seconds: float = 4.0
    client_factory: Callable[[], httpx.AsyncClient] | None = None
    classifier: ClassifierRouter | None = None  # None means rules and lookups only
    llm_budget: DailyBudget = field(default_factory=lambda: DailyBudget(400))

    def new_client(self) -> httpx.AsyncClient:
        if self.client_factory:
            return self.client_factory()
        return httpx.AsyncClient(
            timeout=self.timeout_seconds,
            headers={"User-Agent": "scamchecker/0.1"},
        )


async def _guard(name: str, coro: Awaitable[list[Signal]], timeout: float) -> list[Signal]:
    try:
        return await asyncio.wait_for(coro, timeout)
    except TimeoutError:
        log.warning("lookup %s timed out", name)
    except Exception:  # noqa: BLE001 - lookups must never break check()
        log.exception("lookup %s failed", name)
    return []


async def _sync(fn: Callable[[], list[Signal]]) -> list[Signal]:
    return await asyncio.to_thread(fn)


async def run_lookups(text: str, entities: list[Entity], ctx: LookupContext) -> list[Signal]:
    t = ctx.timeout_seconds
    tasks: list[Awaitable[list[Signal]]] = [
        _guard("sebi", _sync(lambda: check_sebi(text, entities, ctx.store)), t),
        _guard("rbi", _sync(lambda: check_lenders(text, entities, ctx.store)), t),
        _guard("brands", _sync(lambda: check_brands(text, entities)), t),
        _guard("reported", _sync(lambda: check_reported(entities, ctx.store)), t),
    ]
    client: httpx.AsyncClient | None = None
    if ctx.network:
        client = ctx.new_client()
        tasks.append(
            _guard("urls", check_urls(entities, ctx.store, client, ctx.safe_browsing_key), t)
        )
    else:
        tasks.append(_guard("urls", check_urls(entities, ctx.store, _OfflineClient(), ""), t))
    try:
        results = await asyncio.gather(*tasks)
    finally:
        if client is not None:
            await client.aclose()
    return [s for group in results for s in group]


class _OfflineClient(httpx.AsyncClient):
    """A client whose every request fails, so URL lookups only use local data."""

    def __init__(self) -> None:
        super().__init__(transport=httpx.MockTransport(_refuse))


def _refuse(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("network lookups disabled", request=request)
