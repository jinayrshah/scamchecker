"""Mask personal identifiers before any text leaves the bot (LLM calls, logs)."""

from __future__ import annotations

import re

_RULES: list[tuple[re.Pattern[str], str]] = [
    # e-mail before UPI so that the domain part is not left behind
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), "[EMAIL]"),
    (
        re.compile(r"(?<![\w.\-])[a-zA-Z0-9][a-zA-Z0-9.\-_]{0,255}@[a-zA-Z][a-zA-Z0-9]{1,63}\b"),
        "[UPI_ID]",
    ),
    # card numbers: grouped 4-4-4-x, or 16 contiguous digits
    (re.compile(r"(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}[\s-]\d{1,7}(?!\d)"), "[CARD]"),
    (re.compile(r"(?<!\d)\d{16}(?!\d)"), "[CARD]"),
    # Aadhaar: 12 digits, usually grouped 4-4-4
    (re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)"), "[AADHAAR]"),
    # Indian phone numbers with optional +91 / 0 prefix
    (
        re.compile(r"(?<![\w+])(?:(?:\+|00)\s?91[\s-]?|91[\s-]|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"),
        "[PHONE]",
    ),
    (re.compile(r"(?<![\w+])(?:\+?91)?[6-9]\d{2}[\s-]\d{3}[\s-]\d{4}(?!\d)"), "[PHONE]"),
    # PAN: 5 letters, 4 digits, 1 letter
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN]"),
    # bank account numbers: 9-18 digit runs (after phones and cards are gone)
    (re.compile(r"(?<!\d)\d{9,18}(?!\d)"), "[ACCOUNT]"),
    # masked account references like XX1234 / A/c ****1234 are already partial; keep them
]


def mask_pii(text: str) -> str:
    for pat, rep in _RULES:
        text = pat.sub(rep, text)
    return text
