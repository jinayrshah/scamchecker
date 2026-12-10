# Scam Checker

A Telegram bot for India: forward a suspicious message, link, UPI ID, phone number or
investment tip and get a verdict with reasons in seconds. It covers fake investment
advisers and trading groups, illegal loan apps, KYC and account-block phishing, and UPI
payment fraud. It runs entirely on free tiers.

The verdict is one of **Likely scam**, **Suspicious**, **No red flags found** or **Not
enough to judge**. The bot never says "safe". Every reply cites the signals behind it and
the next steps (don't pay, don't share OTPs, call 1930, report at cybercrime.gov.in).

> Status (2026-12-11): MVP stages 0 to 6 are built and tested with mocked services. The bot
> has not yet run against live Telegram, Gemini, Groq or the SEBI/RBI sites, and accuracy is
> measured only on synthetic messages. See [docs/PROGRESS.md](docs/PROGRESS.md).

## How it works

```
Telegram ──webhook──▶ FastAPI (scamchecker/api.py)
                         │
                         ▼
               adapters/telegram_bot.py   commands, buttons, rate limit, storage
                         │  text
                         ▼
               core/pipeline.check(text) ─▶ Verdict
                 1. extract.py       URLs, UPI IDs, phones, SEBI numbers, amounts, return claims, apps
                 2. rules.py         49 YAML rules (English, Hindi, Hinglish)          ┐ run
                 3. lookups/         SEBI + RBI registries, Safe Browsing, domain age,  │ together,
                                     phishing feeds, lookalike brands, user reports    ┘ 4 s timeout
                 4. llm/             Gemini Flash-Lite → Flash, Groq fallback; only when rules
                                     aren't conclusive; PII masked; message fenced as data
                 5. scoring.py       weights and thresholds from data/scoring.yaml
                 6. explain.py       reply built from data/templates.yaml, never free-written
```

The engine (`scamchecker/core`) knows nothing about Telegram, so WhatsApp or a web checker
can reuse it. Rules, weights, pattern cards, brands and templates are YAML under
`scamchecker/data/`, so tuning needs no code change.

| Piece | Free service |
|---|---|
| Hosting | Render free web service (Docker, Singapore), Telegram webhook |
| Database | Turso (libSQL); a local SQLite file in development |
| LLM | Gemini API free tier, Groq free tier as fallback |
| URL reputation | Google Safe Browsing (non-commercial), RDAP, OpenPhish, URLhaus |
| Scheduled jobs | GitHub Actions (registry refresh weekly, URL feeds daily) |
| Errors | Sentry free tier (optional) |

## Run it locally in under 10 minutes

1. Install [uv](https://docs.astral.sh/uv/) and clone the repo.
2. `uv sync`
3. `cp .env.example .env` and set `TELEGRAM_BOT_TOKEN` (create a bot with
   [@BotFather](https://t.me/BotFather)). Optional: `GEMINI_API_KEY` (Google AI Studio),
   `GROQ_API_KEY`, `GOOGLE_SAFE_BROWSING_API_KEY`. Without LLM keys the bot answers from
   rules and lookups only.
4. `uv run python -m scamchecker.adapters.telegram_bot` (long polling, SQLite file
   `scamchecker.db`).
5. Message your bot. `/start`, then forward any message.

Optional data: `uv run python -m scamchecker.ingest.sebi --fetch` loads SEBI's adviser and
analyst lists; `uv run python -m scamchecker.ingest.urlfeeds` loads phishing feeds. Until a
registry has enough rows, "not registered" is never claimed.

## Tests and evaluation

```
uv run ruff check . && uv run mypy && uv run pytest -q
uv run python scripts/evaluate.py            # rules + offline lookups
uv run python scripts/evaluate.py --llm      # with the configured LLM
```

Results are in [docs/EVAL.md](docs/EVAL.md). On synthetic messages, rules alone reach 73%
recall at 96% precision on a held-out set (98% / 100% on the set they were tuned on). The
target is ≥ 90% recall at ≥ 85% precision on 150 real messages with the LLM switched on;
that is not measured yet.

## Deploy (free)

1. Create a free Turso database; note its URL (`sqlite+libsql://<db>-<org>.turso.io?secure=true`)
   and an auth token.
2. On Render, create a Blueprint from this repo (`render.yaml`). Fill in the secrets it asks
   for. `TELEGRAM_WEBHOOK_SECRET` and `USER_HASH_SALT` are generated.
3. On deploy the app registers its Telegram webhook at `<RENDER_EXTERNAL_URL>/telegram/webhook`.
   Check `https://<app>.onrender.com/health/deep`.
4. In GitHub repo settings add secrets `DATABASE_URL`, `TURSO_AUTH_TOKEN` (and optionally
   `URLHAUS_AUTH_KEY`) for the refresh workflows. Optionally set the variable
   `KEEPALIVE_URL` so the free service doesn't sleep. GitHub pauses scheduled workflows in
   repos with no activity for 60 days.

## Privacy

For each check the bot stores a hash of the text, the verdict and which signals fired. The
text itself is stored only when the user taps feedback or reports it. Telegram ids are
stored as salted hashes. Phone numbers, UPI IDs and account, card, Aadhaar and PAN numbers
are masked before any text reaches an LLM and in logs. `/delete` erases a user's data.
Free LLM tiers may use prompts to improve the provider's products; `/privacy` says so.

## Docs

- [docs/PLAN.md](docs/PLAN.md): full plan, stages 0 to 14
- [docs/PROGRESS.md](docs/PROGRESS.md): what's built, decisions, what's needed
- [docs/SOURCES.md](docs/SOURCES.md): data sources, formats and terms
- [docs/EVAL.md](docs/EVAL.md): evaluation results
- [docs/MANUAL_TEST.md](docs/MANUAL_TEST.md), [docs/DEMO.md](docs/DEMO.md)
