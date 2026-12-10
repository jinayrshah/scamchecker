"""check(text) -> Verdict. Stage 0 stub."""

from __future__ import annotations

from scamchecker.core.models import Verdict, VerdictLevel


async def check(text: str) -> Verdict:
    """Return a verdict for a message. Stage 0: always 'not enough to judge'."""
    return Verdict(
        level=VerdictLevel.NOT_ENOUGH,
        reasons=["The checker is still being built, so this is a placeholder answer."],
    )
