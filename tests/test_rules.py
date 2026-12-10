import json
from importlib import resources

import pytest

from scamchecker.core import pipeline
from scamchecker.core.extract import extract, normalise_text
from scamchecker.core.rules import is_high_return, load_rules, parse_rules

RULES = load_rules()


def test_rule_count() -> None:
    assert len(RULES) >= 40


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.id)
def test_rule_has_examples(rule) -> None:  # type: ignore[no-untyped-def]
    assert rule.examples_fire, f"{rule.id} needs a firing example"
    assert rule.examples_no_fire, f"{rule.id} needs a non-firing example"


FIRE = [(r, ex) for r in RULES for ex in r.examples_fire]
NO_FIRE = [(r, ex) for r in RULES for ex in r.examples_no_fire]


@pytest.mark.parametrize(
    ("rule", "text"), FIRE, ids=[f"{r.id}:{i}" for i, (r, _) in enumerate(FIRE)]
)
def test_rule_fires(rule, text) -> None:  # type: ignore[no-untyped-def]
    assert rule.matches(normalise_text(text), extract(text))


@pytest.mark.parametrize(
    ("rule", "text"), NO_FIRE, ids=[f"{r.id}:{i}" for i, (r, _) in enumerate(NO_FIRE)]
)
def test_rule_does_not_fire(rule, text) -> None:  # type: ignore[no-untyped-def]
    assert not rule.matches(normalise_text(text), extract(text))


def test_hindi_variants_cover_15_rules() -> None:
    def has_devanagari(r) -> bool:  # type: ignore[no-untyped-def]
        pats = list(r.any) + [p for g in r.all for p in g]
        return any(any("ऀ" <= ch <= "ॿ" for ch in p.pattern) for p in pats)

    def has_hinglish_example(r) -> bool:  # type: ignore[no-untyped-def]
        words = ("karo", "kare", "hai", "ho", "ke", "ko", "aap", "bhej", "jama", "mat")
        return any(any(f" {w} " in f" {ex.lower()} " for w in words) for ex in r.examples_fire)

    covered = [r.id for r in RULES if has_devanagari(r) or has_hinglish_example(r)]
    assert len(covered) >= 15, covered


def test_parse_rejects_duplicates_and_empty() -> None:
    with pytest.raises(ValueError):
        parse_rules({"rules": [{"id": "a", "weight": 1, "reason": "x", "any": ["a"]}] * 2})
    with pytest.raises(ValueError):
        parse_rules({"rules": [{"id": "a", "weight": 1, "reason": "x"}]})
    with pytest.raises(ValueError):
        parse_rules({"rules": [{"id": "a", "weight": 1, "reason": "x", "entity": "nope"}]})


@pytest.mark.parametrize(
    ("value", "high"),
    [
        ("3% daily", True),
        ("30% monthly", True),
        ("7.1% per annum", False),
        ("2% monthly", False),
        ("double your money", True),
        ("12% p.a.", False),
    ],
)
def test_high_return(value: str, high: bool) -> None:
    assert is_high_return(value) is high


def _seed_messages() -> list[dict[str, str]]:
    path = resources.files("scamchecker.data").joinpath("eval/seed_scams.jsonl")
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


async def test_seed_scams_fire_rules() -> None:
    seeds = _seed_messages()
    assert len(seeds) == 20
    fired = 0
    for s in seeds:
        v = await pipeline.check(s["text"])
        if v.signals:
            fired += 1
    assert fired >= 17, f"only {fired}/20 seed scams fired a rule"


async def test_check_returns_rule_signals() -> None:
    v = await pipeline.check("Share the OTP to get your refund. Call 9876543210 immediately.")
    ids = {s.id for s in v.signals}
    assert "otp_request" in ids
    assert v.level.value in {"suspicious", "likely_scam"}
