# Progress

Updated at the end of every stage. Newest stage at the top of "Stages".

## Mode

Zero spend: free tiers only. Stack swaps from the original plan (decided 2026-12-10):
LLM is Gemini Flash free tier with Groq free tier as fallback, behind a Classifier interface;
hosting is Render's free web service (Singapore) with a Telegram webhook; production DB is
Turso (libSQL), local/dev/test DB is a SQLite file; scheduled refreshes run in GitHub Actions.

## Decisions made without Bhagya (overnight build, 2026-12-10)

Defaults chosen so work could continue. Each can be changed.

| Open decision | Default taken | How to change |
|---|---|---|
| Hosting / DB | Render free (Singapore) + Turso | Already agreed |
| Bot name | Display name "Scam Checker", suggested username `@ScamCheckerIndiaBot` (unverified availability) | Pick in @BotFather; no code depends on it |
| Hindi replies in MVP | No. Hindi and Hinglish input is understood; replies are English (Stage 8 adds languages) | Template change only |
| 150 eval messages | Seeded with synthetic, hand-written examples marked `"source": "synthetic"` so the harness runs; real messages still needed | Add real ones to `scamchecker/data/eval/` |
| Public repo from day 1 | Repo is already public; eval data must stay free of personal details | GitHub settings |
| Python version | 3.12 (CI), 3.13 also works | `pyproject.toml` |
| python-telegram-bot | v22 (plan said v21; v22 is current) | `pyproject.toml` |

## Stages

### Stage 1: Extraction and rules (done)

Built: `core/extract.py` (URLs incl. defanged, shortened and bare-IP links; UPI IDs vs e-mails
split by whether the handle has a dot; Indian mobile and 1800 numbers normalised to +91;
SEBI INA/INH/INZ/INP numbers; rupee amounts incl. lakh/crore; percentage and "double your
money" return claims; remote-access and "download X app" app names). `core/rules.py` loads
42 rules from `data/rules.yaml`. A rule can combine `any` regexes, `all` regex groups, an
entity predicate (e.g. `shortener_url`, `high_return`) and `unless` suppressors. Hindi
(Devanagari) and Hinglish variants on 15+ rules. `pipeline.check()` now returns entities and
rule signals with an interim score-to-level mapping (replaced in Stage 3).

Verified (tests): every entity type has at least 5 positive and 3 negative cases; every rule's
firing and non-firing examples in `rules.yaml` are run as tests; 20 of 20 seed scam messages
(`data/eval/seed_scams.jsonl`, synthetic) fire at least one rule (target 17).

Decisions: rule examples live next to each rule in YAML so adding a rule forces adding its
tests. The seed messages are written by Claude from common public scam patterns, not real
messages; Stage 5 still needs real ones.

### Stage 0: Scaffold (done)

Built: repo layout, `pyproject.toml` (uv), `CLAUDE.md`, `docs/PLAN.md`, this file,
`.env.example`, `settings.py` (pydantic-settings), `core/models.py` (Entity, Signal, Verdict),
stub `pipeline.check()`, Telegram adapter answering /start and echoing a stub verdict,
FastAPI app with `/health`, GitHub Actions CI (ruff, mypy, pytest), Dockerfile.

Verified: `uv run pytest` passes and CI is green on the PR. The /start handler is tested with
a mocked update. Not verified: running against real Telegram (needs a bot token).

## Needs from Bhagya

- Telegram bot token from @BotFather (set `TELEGRAM_BOT_TOKEN`)
- Gemini API key from Google AI Studio (`GEMINI_API_KEY`)
- Groq API key (`GROQ_API_KEY`)

## Next stage

Stage 2: registry and URL lookups.
