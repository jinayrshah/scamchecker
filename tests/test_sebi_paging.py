import httpx
import pytest

from scamchecker.ingest import sebi


def _page(start: int, n: int, total: int) -> str:
    cards = "".join(
        f"<div>Name : Adviser {i}</div><div>Registration No. : INA{i:09d}</div>"
        for i in range(start, start + n)
    )
    return f"<p>{start + 1} to {start + n} of {total} records</p>{cards}"


def test_fetch_category_follows_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    total = 60
    monkeypatch.setattr(sebi, "fetch_text", lambda url: _page(0, 25, total))
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        form = dict(x.split("=", 1) for x in req.content.decode().split("&"))
        seen.append(form["doDirect"])
        page = int(form["doDirect"])
        start = page * 25
        return httpx.Response(200, text=_page(start, max(0, min(25, total - start)), total))

    cfg = {"list_url": "https://x/{intm_id}", "page_url": "https://x/ajax", "max_pages": 50}
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        rows = sebi.fetch_category(c, cfg, 13, "Investment Adviser")
    assert len(rows) == total
    assert len({r.reg_no for r in rows}) == total
    assert seen == ["0", "1", "2"]


def test_fetch_category_stops_on_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sebi, "fetch_text", lambda url: _page(0, 25, 100))
    cfg = {"list_url": "https://x/{intm_id}", "page_url": "https://x/ajax"}
    t = httpx.MockTransport(lambda req: httpx.Response(500))
    with httpx.Client(transport=t) as c:
        rows = sebi.fetch_category(c, cfg, 13, "Investment Adviser")
    assert len(rows) == 25
