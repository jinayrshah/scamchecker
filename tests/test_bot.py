"""Handler tests: the real python-telegram-bot Application with a fake HTTP request layer.

FakeRequest stands in for Telegram's servers, so every handler runs end to end
(routing, filters, callbacks) and we inspect what the bot sent.
"""

import json
import shutil
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from sqlmodel import Session, select
from telegram import Update
from telegram.request import BaseRequest, RequestData

from scamchecker.adapters.ratelimit import RateLimiter
from scamchecker.adapters.telegram_bot import BotDeps, build_application
from scamchecker.storage.db import Check, Feedback, Report, init_db, make_engine
from scamchecker.storage.repo import Repo

BOT_USER = {"id": 999, "is_bot": True, "first_name": "Scam Checker", "username": "testbot"}
USER = {"id": 42, "is_bot": False, "first_name": "Asha"}
CHAT = {"id": 42, "type": "private"}


sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from render_screenshot import render  # noqa: E402


class FakeRequest(BaseRequest):
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._mid = 1000
        self.files: dict[str, bytes] = {}

    async def initialize(self) -> None: ...
    async def shutdown(self) -> None: ...

    @property
    def read_timeout(self) -> float | None:
        return 1.0

    async def do_request(  # type: ignore[override]
        self, url: str, method: str, request_data: RequestData | None = None, *a: Any, **k: Any
    ) -> tuple[int, bytes]:
        name = url.rsplit("/", 1)[-1]
        if "/file/bot" in url:
            return 200, self.files[name]
        params = request_data.parameters if request_data else {}
        self.calls.append((name, dict(params)))
        if name == "getMe":
            result: Any = BOT_USER
        elif name == "getFile":
            fid = str(params["file_id"])
            result = {"file_id": fid, "file_unique_id": fid, "file_path": f"photos/{fid}"}
        elif name in ("sendMessage", "editMessageReplyMarkup"):
            self._mid += 1
            result = {
                "message_id": self._mid,
                "date": 0,
                "chat": CHAT,
                "from": BOT_USER,
                "text": params.get("text", ""),
            }
        else:
            result = True
        return 200, json.dumps({"ok": True, "result": result}).encode()

    def sent(self, method: str = "sendMessage") -> list[dict[str, Any]]:
        return [p for n, p in self.calls if n == method]


class Harness:
    def __init__(self, tmp: Path, limit: int = 20) -> None:
        self.engine = make_engine(f"sqlite:///{tmp / 'bot.db'}", "")
        init_db(self.engine)
        self.repo = Repo(self.engine, "test-salt")
        self.req = FakeRequest()
        deps = BotDeps(repo=self.repo, limiter=RateLimiter(limit), max_chars=4000)
        self.app = build_application(
            "123:TEST", deps, request=self.req, get_updates_request=FakeRequest()
        )
        self._uid = 0

    async def send(self, text: str | None = None, **extra: Any) -> list[dict[str, Any]]:
        self._uid += 1
        msg: dict[str, Any] = {
            "message_id": self._uid,
            "date": 0,
            "chat": CHAT,
            "from": USER,
            **extra,
        }
        if text is not None:
            msg["text"] = text
            if text.startswith("/"):
                cmd = text.split()[0]
                msg["entities"] = [{"type": "bot_command", "offset": 0, "length": len(cmd)}]
        before = len(self.req.calls)
        await self.app.process_update(
            Update.de_json({"update_id": self._uid, "message": msg}, self.app.bot)
        )
        return [p for n, p in self.req.calls[before:] if n == "sendMessage"]

    async def press(
        self, data: str, verdict_text: str, original: str
    ) -> list[tuple[str, dict[str, Any]]]:
        self._uid += 1
        bot_msg = {
            "message_id": 5000 + self._uid,
            "date": 0,
            "chat": CHAT,
            "from": BOT_USER,
            "text": verdict_text,
            "reply_to_message": {
                "message_id": 1,
                "date": 0,
                "chat": CHAT,
                "from": USER,
                "text": original,
            },
        }
        upd = {
            "update_id": self._uid,
            "callback_query": {
                "id": str(self._uid),
                "from": USER,
                "chat_instance": "x",
                "data": data,
                "message": bot_msg,
            },
        }
        before = len(self.req.calls)
        await self.app.process_update(Update.de_json(upd, self.app.bot))
        return self.req.calls[before:]


@pytest.fixture
async def bot(tmp_path: Path) -> AsyncIterator[Harness]:
    h = Harness(tmp_path)
    await h.app.initialize()
    yield h
    await h.app.shutdown()


def button_data(sent: dict[str, Any]) -> list[str]:
    markup = sent.get("reply_markup")
    if markup is None:
        return []
    if isinstance(markup, str):
        data = json.loads(markup)
    elif isinstance(markup, dict):
        data = markup
    else:
        data = markup.to_dict()
    return [b["callback_data"] for row in data["inline_keyboard"] for b in row]


SCAM = "Dear customer your SBI account will be blocked today. Update PAN at http://sbi-pan.xyz"


async def test_start_help_privacy(bot: Harness) -> None:
    assert "Forward me" in (await bot.send("/start"))[0]["text"]
    assert "1930" in (await bot.send("/help"))[0]["text"]
    assert "hash" in (await bot.send("/privacy"))[0]["text"]


async def test_plain_text_gets_verdict_with_buttons(bot: Harness) -> None:
    out = await bot.send(SCAM)
    assert len(out) == 1
    assert "Likely scam" in out[0]["text"] and out[0]["parse_mode"] == "HTML"
    data = button_data(out[0])
    assert any(d.startswith("fb:1:") for d in data) and any(d.startswith("rp:") for d in data)
    assert bot.req.sent("sendChatAction")  # typing indicator
    with Session(bot.engine) as s:
        rows = s.exec(select(Check)).all()
    assert len(rows) == 1 and rows[0].text is None  # text not stored by default


async def test_forwarded_message(bot: Harness) -> None:
    out = await bot.send(
        SCAM, forward_origin={"type": "hidden_user", "sender_user_name": "X", "date": 0}
    )
    assert "Likely scam" in out[0]["text"]


async def test_check_command_with_args_and_reply(bot: Harness) -> None:
    assert "Likely scam" in (await bot.send("/check " + SCAM))[0]["text"]
    out = await bot.send(
        "/check",
        reply_to_message={"message_id": 77, "date": 0, "chat": CHAT, "from": USER, "text": SCAM},
    )
    assert "Likely scam" in out[0]["text"]
    assert "/check" in (await bot.send("/check"))[0]["text"]


async def test_feedback_button_stores_feedback_and_text(bot: Harness) -> None:
    out = await bot.send(SCAM)
    fb = next(d for d in button_data(out[0]) if d.startswith("fb:0:"))
    calls = await bot.press(fb, out[0]["text"], SCAM)
    assert any(n == "answerCallbackQuery" for n, _ in calls)
    with Session(bot.engine) as s:
        f = s.exec(select(Feedback)).one()
        c = s.exec(select(Check)).one()
    assert f.helpful is False and c.text == SCAM


async def test_report_button_and_command_store_entities(bot: Harness) -> None:
    text = "Pay Rs 500 processing fee for your loan to loan.help@ybl or call 9876543210"
    out = await bot.send(text)
    rp = next(d for d in button_data(out[0]) if d.startswith("rp:"))
    await bot.press(rp, out[0]["text"], text)
    with Session(bot.engine) as s:
        reports = s.exec(select(Report)).all()
        check = s.exec(select(Check)).one()
    assert {(r.kind, r.value) for r in reports} == {
        ("upi", "loan.help@ybl"),
        ("phone", "+919876543210"),
    }
    assert check.reported and check.text == text

    out2 = await bot.send(
        "/report",
        reply_to_message={
            "message_id": 78,
            "date": 0,
            "chat": CHAT,
            "from": USER,
            "text": "x@ybl pay",
        },
    )
    assert "Thanks for reporting" in out2[0]["text"]
    assert "/report" in (await bot.send("/report"))[0]["text"]


async def test_delete_erases_user_rows(bot: Harness) -> None:
    out = await bot.send(SCAM)
    await bot.press(
        next(d for d in button_data(out[0]) if d.startswith("rp:")), out[0]["text"], SCAM
    )
    reply = await bot.send("/delete")
    assert "erased" in reply[0]["text"]
    with Session(bot.engine) as s:
        assert s.exec(select(Check)).all() == []
        assert s.exec(select(Report)).all() == []
    assert "nothing stored" in (await bot.send("/delete"))[0]["text"]


async def test_too_long_message(bot: Harness) -> None:
    out = await bot.send("a " * 2500)
    assert "too long" in out[0]["text"]


async def test_no_checkable_content(bot: Harness) -> None:
    out = await bot.send("hi")
    assert "Not enough to judge" in out[0]["text"]
    out = await bot.send(
        None,
        sticker={
            "file_id": "s",
            "file_unique_id": "u",
            "width": 1,
            "height": 1,
            "is_animated": False,
            "is_video": False,
            "type": "regular",
        },
    )
    assert "Voice notes and videos" in out[0]["text"]


async def test_rate_limit(tmp_path: Path) -> None:
    h = Harness(tmp_path, limit=2)
    await h.app.initialize()
    try:
        await h.send(SCAM)
        await h.send(SCAM)
        out = await h.send(SCAM)
        assert "limit of 2 checks" in out[0]["text"]
    finally:
        await h.app.shutdown()


def test_rate_limiter_window() -> None:
    rl = RateLimiter(limit=2, window_seconds=10)
    assert rl.allow(1, 0) and rl.allow(1, 1) and not rl.allow(1, 2)
    assert rl.allow(2, 2)
    assert rl.allow(1, 11)


def test_user_hash_is_salted() -> None:
    a = Repo(make_engine("sqlite://", ""), "s1").user_hash(42)
    b = Repo(make_engine("sqlite://", ""), "s2").user_hash(42)
    assert a != b and "42" not in a


def _photo(fid: str, size: int = 1000) -> list[dict[str, Any]]:
    return [{"file_id": fid, "file_unique_id": fid, "width": 720, "height": 400, "file_size": size}]


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="no tesseract")
async def test_screenshot_is_checked(bot: Harness) -> None:
    bot.req.files["shot1"] = render(
        "Dear customer your SBI KYC is expired, account will be blocked today. "
        "Update now: http://sbi-kyc-update.xyz"
    )
    out = await bot.send(None, photo=_photo("shot1"))
    assert "Likely scam" in out[-1]["text"]
    assert "read this from your image" in out[-1]["text"]


async def test_qr_photo_shows_payment_summary(
    bot: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scamchecker.core import vision

    monkeypatch.setattr(vision, "ocr", lambda img: "Scan to receive your cashback")
    bot.req.files["qr1"] = render("", qr="upi://pay?pa=cash.back@ybl&am=999")
    out = await bot.send(None, photo=_photo("qr1"))
    text = out[-1]["text"]
    assert "Likely scam" in text
    assert "sends ₹999 from your account" in text


async def test_unreadable_and_oversized_images(
    bot: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scamchecker.core import vision

    monkeypatch.setattr(vision, "ocr", lambda img: "")
    bot.req.files["blank"] = render("")
    out = await bot.send(None, photo=_photo("blank"))
    assert "couldn't read" in out[-1]["text"]
    out = await bot.send(None, photo=_photo("huge", size=50 * 1024 * 1024))
    assert "too large" in out[-1]["text"]
