import shutil
import sys
from pathlib import Path

import pytest

from scamchecker.core import pipeline, vision
from scamchecker.core.models import VerdictLevel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from render_screenshot import render  # noqa: E402

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="no tesseract")


def test_parse_upi() -> None:
    u = vision.parse_upi("upi://pay?pa=refund.desk@ybl&pn=SBI%20Refund&am=4999&cu=INR")
    assert u is not None
    assert (u.vpa, u.name, u.amount) == ("refund.desk@ybl", "SBI Refund", "4999")
    assert "₹4999" in u.summary and "from your account" in u.summary
    assert vision.parse_upi("https://example.com") is None
    assert vision.parse_upi("upi://pay?pn=NoVpa") is None


def test_qr_decoded_without_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vision, "ocr", lambda img: "")
    png = render("", qr="upi://pay?pa=shop@okaxis&pn=Shop&am=250")
    out = vision.read_image(png)
    assert out.upi and out.upi[0].amount == "250"
    assert "QR code: upi://pay?pa=shop@okaxis" in out.text


def test_bad_image_fails_soft() -> None:
    assert vision.read_image(b"not an image").empty


def test_missing_tesseract_fails_soft(monkeypatch: pytest.MonkeyPatch) -> None:
    import pytesseract

    def boom(*a: object, **k: object) -> str:
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(pytesseract, "image_to_string", boom)
    assert vision.read_image(render("hello")).ocr_text == ""


@needs_tesseract
@pytest.mark.parametrize("dark", [False, True])
async def test_screenshot_to_verdict(dark: bool) -> None:
    msg = (
        "Dear customer your SBI KYC is expired, account will be blocked today. "
        "Update now: http://sbi-kyc-update.xyz"
    )
    out = vision.read_image(render(msg, dark=dark))
    assert "kyc" in out.ocr_text.lower()
    verdict = await pipeline.check(out.text)
    assert verdict.level == VerdictLevel.LIKELY_SCAM


@needs_tesseract
async def test_scan_to_receive_qr_is_flagged() -> None:
    png = render(
        "Congratulations! Scan this QR code to receive your Rs 5000 cashback.",
        qr="upi://pay?pa=cashback.offer@ybl&am=5000",
    )
    out = vision.read_image(png)
    verdict = await pipeline.check(out.text)
    assert any(s.id == "qr_upi_pay_to_receive" for s in verdict.signals)
    assert verdict.level == VerdictLevel.LIKELY_SCAM


def test_unwrap_joins_wrapped_lines() -> None:
    assert vision.unwrap("15,000 return. Zero\nrisk.\n\nNext para") == (
        "15,000 return. Zero risk.\nNext para"
    )
