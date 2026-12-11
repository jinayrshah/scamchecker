"""The 12 conversations of docs/MANUAL_TEST.md, run against the fake Telegram server."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from tests.test_bot import CHAT, SCAM, USER, Harness, button_data


@pytest.fixture
async def bot(tmp_path: Path) -> AsyncIterator[Harness]:
    h = Harness(tmp_path)
    await h.app.initialize()
    yield h
    await h.app.shutdown()


async def test_manual_script(bot: Harness) -> None:
    # 1, 2
    assert "never call anything" in (await bot.send("/start"))[0]["text"]
    assert "1930" in (await bot.send("/help"))[0]["text"]
    # 3
    v3 = (
        await bot.send(
            SCAM, forward_origin={"type": "hidden_user", "sender_user_name": "X", "date": 0}
        )
    )[0]
    assert "Likely scam" in v3["text"] and "1930" in v3["text"] and "sbi-pan.xyz" in v3["text"]
    assert len(button_data(v3)) == 3
    # 4
    fb = next(d for d in button_data(v3) if d.startswith("fb:0:"))
    calls = await bot.press(fb, v3["text"], SCAM)
    edits = [p for n, p in calls if n == "editMessageReplyMarkup"]
    assert edits and len(button_data(edits[0])) == 1
    # 5
    wrong = "Sir I sent Rs 3000 by mistake to your Google Pay, please return the money"
    v5 = (await bot.send(wrong))[0]
    assert "Suspicious" in v5["text"] or "Likely scam" in v5["text"]
    # 6
    otp = "Your OTP for login is 482913. Do not share it with anyone. -SBI"
    assert "Likely scam" not in (await bot.send(otp))[0]["text"]
    # 7
    assert "Not enough to judge" in (await bot.send("rahul.sharma@okaxis"))[0]["text"]
    # 8
    v8 = (
        await bot.send(
            "/check",
            reply_to_message={
                "message_id": 5,
                "date": 0,
                "chat": CHAT,
                "from": USER,
                "text": wrong,
            },
        )
    )[0]
    assert v8["text"].splitlines()[0] == v5["text"].splitlines()[0]
    # 9
    rp = next(d for d in button_data(v3) if d.startswith("rp:"))
    calls = await bot.press(rp, v3["text"], SCAM)
    assert any("Thanks for reporting" in p.get("text", "") for n, p in calls if n == "sendMessage")
    # 10
    assert "too long" in (await bot.send("x" * 4500))[0]["text"]
    # 11
    sticker = {
        "file_id": "s",
        "file_unique_id": "u",
        "width": 1,
        "height": 1,
        "is_animated": False,
        "is_video": False,
        "type": "regular",
    }
    assert "Voice notes and videos" in (await bot.send(None, sticker=sticker))[0]["text"]
    # 12
    assert "erased" in (await bot.send("/delete"))[0]["text"]
    assert "nothing stored" in (await bot.send("/delete"))[0]["text"]
