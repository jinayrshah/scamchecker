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

Stage 1: extraction and rules.
