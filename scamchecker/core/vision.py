"""Read text and QR codes from images (screenshots, photos of posters).

Everything runs locally: OCR with Tesseract (English + Hindi) and QR decoding with
zxing-cpp. Images never leave the bot; only the extracted text goes through the normal
pipeline, which masks personal numbers before any LLM call.

Fails soft: a missing Tesseract binary, a corrupt image or a timeout gives empty text.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlparse

log = logging.getLogger(__name__)

MAX_PIXELS = 12_000_000  # refuse decompression bombs
OCR_LANGS = "eng+hin"
OCR_TIMEOUT_S = 20


@dataclass(frozen=True)
class UpiQr:
    """A decoded upi://pay link. Scanning one always sends money from the scanner."""

    vpa: str
    name: str = ""
    amount: str = ""
    note: str = ""

    @property
    def summary(self) -> str:
        amount = f"₹{self.amount}" if self.amount else "an amount you type"
        who = f"{self.name} ({self.vpa})" if self.name else self.vpa
        return f"UPI payment QR: scanning it sends {amount} from your account to {who}."


@dataclass
class ImageText:
    text: str = ""  # OCR text plus one line per decoded QR code
    ocr_text: str = ""
    qr_codes: list[str] = field(default_factory=list)
    upi: list[UpiQr] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.text.strip()


def parse_upi(uri: str) -> UpiQr | None:
    u = urlparse(uri.strip())
    if u.scheme.lower() != "upi" or u.netloc.lower() not in {"pay", "mandate"}:
        return None
    q = {k.lower(): unquote(v[0]).strip() for k, v in parse_qs(u.query).items() if v}
    vpa = q.get("pa", "")
    if not vpa:
        return None
    return UpiQr(vpa=vpa, name=q.get("pn", ""), amount=q.get("am", ""), note=q.get("tn", ""))


def _open(data: bytes):  # type: ignore[no-untyped-def]
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    if img.width * img.height > MAX_PIXELS:
        raise ValueError("image too large")
    img.load()
    return img.convert("RGB")


def decode_qr(img) -> list[str]:  # type: ignore[no-untyped-def]
    try:
        import zxingcpp

        return [r.text for r in zxingcpp.read_barcodes(img) if r.text]
    except Exception as e:  # noqa: BLE001 - fail soft
        log.warning("QR decode failed: %s", type(e).__name__)
        return []


def ocr(img) -> str:  # type: ignore[no-untyped-def]
    try:
        import pytesseract
        from PIL import ImageOps, ImageStat

        gray = ImageOps.grayscale(img)
        if gray.width > 2000:  # big photos: OCR time and memory grow with pixels
            gray = gray.resize((2000, int(gray.height * 2000 / gray.width)))
        elif gray.width < 1000:  # small screenshots read better enlarged
            scale = 1000 / gray.width
            gray = gray.resize((1000, int(gray.height * scale)))
        if ImageStat.Stat(gray).mean[0] < 110:  # dark mode: invert
            gray = ImageOps.invert(gray)
        text: str = pytesseract.image_to_string(gray, lang=OCR_LANGS, timeout=OCR_TIMEOUT_S)
        return unwrap(text)
    except Exception as e:  # noqa: BLE001 - fail soft (no binary, timeout, bad image)
        log.warning("OCR failed: %s", type(e).__name__)
        return ""


def unwrap(text: str) -> str:
    """Join lines that a screenshot wrapped only for width, so phrases split across lines
    ("Zero / risk") still match the rules. Blank lines (paragraph breaks) are kept."""
    paras = re.split(r"\n\s*\n", text)
    out = [" ".join(line.strip() for line in p.splitlines() if line.strip()) for p in paras]
    return "\n".join(p for p in out if p)


def read_image(data: bytes) -> ImageText:
    try:
        img = _open(data)
    except Exception as e:  # noqa: BLE001
        log.warning("could not open image: %s", type(e).__name__)
        return ImageText()
    codes = decode_qr(img)
    text = ocr(img)
    upis = [u for u in (parse_upi(c) for c in codes) if u is not None]
    lines = [text] if text else []
    for c in codes:
        lines.append(f"QR code: {c}")
    return ImageText(text="\n".join(lines), ocr_text=text, qr_codes=codes, upi=upis)
