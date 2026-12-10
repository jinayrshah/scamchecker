import asyncio
import json
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session

from scamchecker.core import pipeline
from scamchecker.core.extract import extract
from scamchecker.core.lookups import urls as urls_mod
from scamchecker.core.lookups.base import InMemoryRegistry, LenderRecord, SebiRecord
from scamchecker.core.lookups.brands import check_brands, lookalike_brand
from scamchecker.core.lookups.rbi import check_lenders
from scamchecker.core.lookups.reported import check_reported
from scamchecker.core.lookups.runner import LookupContext, run_lookups
from scamchecker.core.lookups.sebi import check_sebi
from scamchecker.ingest.common import IngestError, guarded_replace
from scamchecker.ingest.rbi import parse_lender_html
from scamchecker.ingest.sebi import parse_sebi_html
from scamchecker.ingest.urlfeeds import parse_plain_feed, parse_urlhaus_csv
from scamchecker.storage.db import (
    BadUrl,
    Report,
    SebiIntermediary,
    SqlRegistry,
    init_db,
    make_engine,
)

FIX = Path(__file__).parent / "fixtures"


def big_sebi_registry() -> InMemoryRegistry:
    reg = InMemoryRegistry()
    for i in range(600):
        no = f"INA{i:09d}"
        reg.sebi[no] = SebiRecord(no, f"Adviser Number {i}", "Investment Adviser")
    reg.sebi["INA000012345"] = SebiRecord("INA000012345", "ASHA ADVISORS", "Investment Adviser")
    return reg


def ids(signals) -> set[str]:  # type: ignore[no-untyped-def]
    return {s.id for s in signals}


# ------------------------------------------------------------------ SEBI


def test_known_adviser_matches() -> None:
    text = "Our adviser is SEBI registered INA000012345"
    sigs = check_sebi(text, extract(text), big_sebi_registry())
    assert ids(sigs) == {"sebi_reg_found"}
    assert "ASHA ADVISORS" in sigs[0].reason
    assert sigs[0].weight < 0


def test_made_up_number_is_hard_signal() -> None:
    text = "SEBI Reg INA999999999, guaranteed returns"
    sigs = check_sebi(text, extract(text), big_sebi_registry())
    assert ids(sigs) == {"sebi_reg_not_found"}
    assert sigs[0].hard


def test_empty_registry_is_unknown_not_unregistered() -> None:
    text = "SEBI Reg INA999999999"
    assert check_sebi(text, extract(text), InMemoryRegistry()) == []


def test_claim_without_number() -> None:
    text = "We are SEBI registered experts, join now"
    assert ids(check_sebi(text, extract(text), big_sebi_registry())) == {"sebi_claim_no_number"}
    text2 = "ASHA ADVISORS is SEBI registered"
    assert check_sebi(text2, extract(text2), big_sebi_registry()) == []


# ------------------------------------------------------------------ RBI


def lender_registry() -> InMemoryRegistry:
    reg = InMemoryRegistry()
    reg.lenders = [LenderRecord(f"NBFC {i} Limited", "", "nbfc") for i in range(250)]
    reg.lenders.append(LenderRecord("Example Finance Limited", "KreditKar", "dla"))
    return reg


def test_registered_loan_app_matches() -> None:
    text = "Download the KreditKar app for a personal loan"
    assert ids(check_lenders(text, extract(text), lender_registry())) == {"loan_app_registered"}


def test_unknown_loan_app_flagged() -> None:
    text = "Install the RupeeRocket app for instant loan"
    assert ids(check_lenders(text, extract(text), lender_registry())) == {"loan_app_not_registered"}


def test_loan_lookup_needs_loan_context_and_data() -> None:
    text = "Install the RupeeRocket app for games"
    assert check_lenders(text, extract(text), lender_registry()) == []
    text2 = "Install the RupeeRocket app for instant loan"
    assert check_lenders(text2, extract(text2), InMemoryRegistry()) == []


# ------------------------------------------------------------------ brands


@pytest.mark.parametrize(
    "host",
    [
        "sbi-kyc-update.xyz",
        "hdfcbank-verify.com",
        "www.onlinesbi-login.in",
        "hdfcbnak.com",
        "icici.rewards-points.top",
        "paytm-kyc.online",
    ],
)
def test_lookalike_bank_domain_flagged(host: str) -> None:
    assert lookalike_brand(host) is not None
    sigs = check_brands("", extract(f"visit http://{host}/x"))
    assert ids(sigs) == {"lookalike_domain"} and sigs[0].hard


@pytest.mark.parametrize(
    "host",
    [
        "www.onlinesbi.sbi",
        "netbanking.hdfcbank.com",
        "www.icicibank.com",
        "incometax.gov.in",
        "google.com",
        "example.org",
        "paytm.com",
    ],
)
def test_official_or_unrelated_not_flagged(host: str) -> None:
    assert lookalike_brand(host) is None


# ------------------------------------------------------------------ reported


def test_reported_soft_then_hard() -> None:
    reg = InMemoryRegistry()
    es = extract("pay to fraud@ybl")
    assert check_reported(es, reg) == []
    reg.reports[("upi", "fraud@ybl")] = 1
    s = check_reported(es, reg)
    assert ids(s) == {"reported_by_users"} and not s[0].hard
    reg.reports[("upi", "fraud@ybl")] = 3
    assert check_reported(es, reg)[0].hard


# ------------------------------------------------------------------ URLs (network mocked)


def mock_client(handler) -> httpx.AsyncClient:  # type: ignore[no-untyped-def]
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _clear_url_cache() -> None:
    urls_mod.clear_cache()


async def test_url_lookups_mocked() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "bit.ly":
            return httpx.Response(301, headers={"location": "http://evil-kyc.example/login"})
        if req.url.host == "evil-kyc.example":
            return httpx.Response(200)
        if req.url.host == "safebrowsing.googleapis.com":
            body = json.loads(req.content)
            hits = [e for e in body["threatInfo"]["threatEntries"] if "evil" in e["url"]]
            return httpx.Response(200, json={"matches": [{"threat": h} for h in hits]})
        if req.url.host == "rdap.org":
            return httpx.Response(
                200,
                json={
                    "events": [{"eventAction": "registration", "eventDate": "2026-12-01T00:00:00Z"}]
                },
            )
        return httpx.Response(404)

    es = extract("Update KYC now bit.ly/abc123")
    async with mock_client(handler) as client:
        sigs = await urls_mod.check_urls(es, InMemoryRegistry(), client, "fake-key")
    got = ids(sigs)
    assert "short_link_destination" in got
    assert "safe_browsing_hit" in got
    assert "domain_very_new" in got


async def test_known_bad_url_from_feed_table() -> None:
    reg = InMemoryRegistry(bad_urls={"phish.example": "OpenPhish"})
    es = extract("login at http://phish.example/x")

    def fail(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    async with mock_client(fail) as client:
        sigs = await urls_mod.check_urls(es, reg, client, "key")
    assert ids(sigs) == {"known_bad_url"}


async def test_url_lookup_network_failure_is_silent() -> None:
    def fail(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    async with mock_client(fail) as client:
        sigs = await urls_mod.check_urls(
            extract("go to bit.ly/x1"), InMemoryRegistry(), client, "k"
        )
    assert sigs == []


# ------------------------------------------------------------------ fail-soft


class ExplodingStore(InMemoryRegistry):
    def sebi_count(self) -> int:
        raise RuntimeError("db down")

    def report_count(self, kind: str, value: str) -> int:
        raise RuntimeError("db down")

    def lender_count(self) -> int:
        raise RuntimeError("db down")

    def bad_url_source(self, url: str, host: str) -> str | None:
        raise RuntimeError("db down")


async def test_lookup_failure_never_crashes_check() -> None:
    ctx = LookupContext(store=ExplodingStore())
    v = await pipeline.check(
        "SEBI reg INA000000001 loan app: install the X app, pay to a@ybl http://sbi-kyc.xyz", ctx
    )
    assert v.level is not None
    assert "lookalike_domain" in ids(v.signals)  # brand check needs no store and still runs


async def test_slow_lookup_times_out() -> None:
    class SlowStore(InMemoryRegistry):
        def sebi_count(self) -> int:
            import time

            time.sleep(0.5)
            return 0

    ctx = LookupContext(store=SlowStore(), timeout_seconds=0.1)
    sigs = await asyncio.wait_for(run_lookups("INA000000001", extract("INA000000001"), ctx), 2)
    assert sigs == []


async def test_network_off_by_default() -> None:
    v = await pipeline.check("visit http://example-new-site.com now")
    assert "domain_very_new" not in ids(v.signals)


# ------------------------------------------------------------------ ingest + SQL store


def test_parse_sebi_fixture() -> None:
    rows = parse_sebi_html((FIX / "sebi_ia_sample.html").read_text(), "Investment Adviser")
    got = {r.reg_no: r.name for r in rows}
    assert got == {
        "INA000001111": "ASHA FINANCIAL ADVISORS PRIVATE LIMITED",
        "INA000002222": "RAVI KUMAR",
        "INH000003333": "MEERA RESEARCH LLP",
    }


def test_parse_dla_fixture() -> None:
    rows = parse_lender_html((FIX / "dla_sample.html").read_text(), "dla")
    assert [(r.name, r.app_name) for r in rows][:2] == [
        ("Example Finance Limited", "KreditKar"),
        ("Sample Capital NBFC Pvt Ltd", "PaisaJaldi"),
    ]


def test_parse_feeds() -> None:
    rows = parse_plain_feed("# c\nhttp://Bad.example/x\nhttps://b.example\n", "OpenPhish")
    assert {r.key for r in rows} == {"http://bad.example/x", "https://b.example"}
    csv_text = '# header\n"1","2026-12-01","http://mal.example/a.apk","online","","malware_download","","",""\n'
    assert [r.key for r in parse_urlhaus_csv(csv_text)] == ["http://mal.example/a.apk"]


def test_sql_registry_and_guarded_replace(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}", "")
    init_db(engine)
    rows = [SebiIntermediary(reg_no=f"INA{i:09d}", name=f"A {i}", category="IA") for i in range(10)]
    assert guarded_replace(engine, SebiIntermediary, list(rows)) == 10
    with pytest.raises(IngestError):
        guarded_replace(engine, SebiIntermediary, list(rows[:2]))
    with pytest.raises(IngestError):
        guarded_replace(engine, SebiIntermediary, [])
    store = SqlRegistry(engine)
    assert store.sebi_count() == 10
    assert store.sebi_by_reg("ina000000003") is not None
    assert store.sebi_by_reg("INA999999999") is None
    with Session(engine) as s:
        s.add(BadUrl(key="phish.example", source="OpenPhish"))
        s.add(Report(kind="upi", value="x@ybl", reporter_hash="a"))
        s.add(Report(kind="upi", value="x@ybl", reporter_hash="a"))
        s.add(Report(kind="upi", value="x@ybl", reporter_hash="b"))
        s.commit()
    assert store.bad_url_source("http://phish.example/x", "phish.example") == "OpenPhish"
    assert store.report_count("upi", "x@ybl") == 2  # distinct reporters
