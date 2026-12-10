# Conventions for every session

Read `docs/PLAN.md` (the stage you are on) and `docs/PROGRESS.md` before starting work.

## Commands

```
uv sync                      # install
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest -q             # live tests are skipped unless SCAMCHECKER_LIVE_TESTS=1
uv run python -m scamchecker.adapters.telegram_bot   # run the bot locally (long polling)
uv run uvicorn scamchecker.api:app                   # run the web app (webhook mode)
```

## Rules

- `scamchecker/core` must never import from `scamchecker/adapters` or `scamchecker/storage`.
  The engine knows nothing about Telegram.
- Every lookup fails soft: on timeout or error it returns no signal (unknown), never
  "unregistered" and never an exception out of `check()`.
- Every rule in `data/rules.yaml` has one firing and one non-firing test.
- Weights, thresholds, rules and pattern cards live in YAML under `scamchecker/data/`.
  Tuning never needs a code change.
- No secrets in code or in the repo. Config comes from env vars via `scamchecker/settings.py`.
- External services are mocked in tests. Tests that need real keys are marked
  `@pytest.mark.live` and skipped by default.
- Phone numbers, UPI IDs, account numbers and Aadhaar numbers are masked before any text
  leaves the bot (LLM calls) and in logs.
- Zero spend: only free tiers (Gemini free, Groq free, Render free, Turso free, GitHub Actions).
- The bot never tells a user a message is "safe".
- One stage per PR. Update `docs/PROGRESS.md` at the end of every stage.
