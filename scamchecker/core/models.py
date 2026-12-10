"""Core data types shared by every layer. No Telegram or storage knowledge here."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class EntityKind(StrEnum):
    URL = "url"
    UPI = "upi"
    PHONE = "phone"
    SEBI_REG = "sebi_reg"
    AMOUNT = "amount"
    RETURN_CLAIM = "return_claim"
    APP_NAME = "app_name"
    EMAIL = "email"


class Family(StrEnum):
    ADVISER = "adviser"  # fake investment advisers and trading groups
    LOAN_APP = "loan_app"  # illegal loan apps
    KYC = "kyc"  # KYC and account-block phishing
    UPI = "upi"  # UPI payment fraud
    GENERIC = "generic"  # signals that apply to any family


class SignalSource(StrEnum):
    RULE = "rule"
    LOOKUP = "lookup"
    LLM = "llm"


class VerdictLevel(StrEnum):
    LIKELY_SCAM = "likely_scam"
    SUSPICIOUS = "suspicious"
    NO_RED_FLAGS = "no_red_flags"
    NOT_ENOUGH = "not_enough"


class Entity(BaseModel):
    kind: EntityKind
    value: str  # normalised value, e.g. "+919876543210" or "https://bit.ly/x"
    raw: str = ""  # the text as it appeared in the message

    model_config = {"frozen": True}


class Signal(BaseModel):
    id: str
    family: Family = Family.GENERIC
    weight: float = 0.0
    reason: str
    source: SignalSource = SignalSource.RULE
    hard: bool = False  # a hard signal forces at least SUSPICIOUS
    # Negative weights are allowed for evidence that lowers suspicion
    # (e.g. a registration number that matches SEBI's list).


class Verdict(BaseModel):
    level: VerdictLevel
    family: Family | None = None
    score: float = 0.0
    reasons: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    signals: list[Signal] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    llm_used: bool = False
