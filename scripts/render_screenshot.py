"""Render message text as a phone-style chat screenshot (for tests and the image eval).

Synthetic only: real screenshots go in scamchecker/data/eval/images/ when collected.
"""

from __future__ import annotations

import io
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/truetype/noto")]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for d in FONT_DIRS:
        for name in ("DejaVuSans.ttf", "NotoSans-Regular.ttf"):
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default(size=size)


def render(text: str, *, dark: bool = False, width: int = 720, qr: str = "") -> bytes:
    font = _font(30)
    lines: list[str] = []
    for para in text.splitlines() or [""]:
        lines += textwrap.wrap(para, 38) or [""]
    line_h = 42
    qr_img = None
    if qr:
        import zxingcpp

        code = zxingcpp.create_barcode(qr, zxingcpp.BarcodeFormat.QRCode)
        qr_img = Image.fromarray(zxingcpp.write_barcode_to_image(code, scale=8)).convert("RGB")
    height = 160 + line_h * len(lines) + (qr_img.height + 40 if qr_img else 0)
    bg, bubble, fg = (
        ("#0e1621", "#182533", "#ffffff") if dark else ("#e5ddd5", "#ffffff", "#111111")
    )
    img = Image.new("RGB", (width, height), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 80], fill="#075e54" if not dark else "#17212b")
    d.text((30, 22), "VM-SBIINB", fill="#ffffff", font=_font(30))
    d.rounded_rectangle([20, 110, width - 20, 130 + line_h * len(lines)], 18, fill=bubble)
    for i, line in enumerate(lines):
        d.text((40, 120 + i * line_h), line, fill=fg, font=font)
    if qr_img:
        img.paste(qr_img, (40, 150 + line_h * len(lines)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
