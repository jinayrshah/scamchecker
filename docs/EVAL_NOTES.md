> **Read this first.** Every message in these sets is synthetic: written by Claude from
> common public scam patterns on 2026-12-10, not collected from real inboxes. The Stage 5
> target (≥ 90% recall at ≥ 85% precision on 150 real messages) is **not yet verified**.
>
> - `eval_v1.jsonl` (100 scam, 50 legit) is the **tuning set**. Before tuning, rules alone
>   scored 74.0% recall and 94.9% precision on it. Rules were then tuned on it, so its
>   numbers below are optimistic.
> - `holdout_v1.jsonl` (30 scam, 15 legit) was written **after** tuning and has not been
>   tuned on. It is the fairer estimate for rules alone.
> - These runs use rules and offline lookups only: no LLM (no API keys yet) and no network
>   lookups (Safe Browsing, domain age). The LLM layer is meant to catch what rules miss,
>   which is mostly the holdout misses below. Rerun with `--llm` once keys are set.
>
> Next: replace or extend with real messages (forwarded spam, Reddit and news examples,
> with personal details removed), keep a held-out split, and rerun
> `uv run python scripts/evaluate.py --llm --write`.
