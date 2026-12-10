"""The Classifier interface. Gemini and Groq implement it; tests use fakes."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, Field


class LLMLabel(StrEnum):
    SCAM = "scam"
    SUSPICIOUS = "suspicious"
    LEGITIMATE = "legitimate"
    UNCLEAR = "unclear"


class LLMReason(BaseModel):
    quote: str = Field(description="Exact words copied from the message")
    pattern_id: str | None = Field(default=None, description="Matching pattern card id")


class LLMResult(BaseModel):
    label: LLMLabel
    family: str = "none"  # adviser, loan_app, kyc, upi, other, none
    confidence: float = Field(ge=0, le=1)
    reasons: list[LLMReason] = Field(default_factory=list, max_length=3)
    provider: str = ""
    model: str = ""


# JSON schema shared by both providers (Groq strict mode needs every property required and
# additionalProperties false; nullable fields use a type list).
RESULT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": [label.value for label in LLMLabel]},
        "family": {
            "type": "string",
            "enum": ["adviser", "loan_app", "kyc", "upi", "other", "none"],
        },
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "reasons": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "quote": {"type": "string"},
                    "pattern_id": {"type": ["string", "null"]},
                },
                "required": ["quote", "pattern_id"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["label", "family", "confidence", "reasons"],
    "additionalProperties": False,
}


class ClassifierError(RuntimeError):
    """Any provider failure: HTTP error, 429, timeout, invalid JSON."""


class RateLimited(ClassifierError):
    pass


class Classifier(Protocol):
    name: str

    async def classify(self, system: str, user: str) -> LLMResult: ...
