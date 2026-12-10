# Evaluation (2026-12-10)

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


## eval_v1.jsonl

Mode: rules + lookups only (no LLM, network lookups off). Messages: 150 (synthetic: 150).

| Metric | Value | Target |
|---|---|---|
| Recall on scams | 98.0% (98/100) | ≥ 90% |
| Precision | 100.0% (98/98) | ≥ 85% |
| Legit bank OTP marked Likely scam | 0 | 0 |
| Latency p50 / p95 | 1 ms / 2 ms | p95 < 10 s |

### Recall by family

| Family | Flagged | Total |
|---|---|---|
| adviser | 24 | 25 |
| kyc | 25 | 25 |
| loan_app | 25 | 25 |
| upi | 24 | 25 |

### Confusion matrix (label × verdict)

| Label | likely_scam | suspicious | no_red_flags | not_enough |
|---|---|---|---|---|
| scam | 34 | 64 | 2 | 0 |
| legit | 0 | 0 | 50 | 0 |

### Missed scams (2)

- `s004` no_red_flags: Download 'SMC Global Pro' institutional app for special IPO quota. Our members got 100% allotment in last 5 IP
- `s099` no_red_flags: Earn Rs 500 for every Instagram page you follow. Daily payment through UPI. Contact our HR on Telegram.

### False alarms (0)


## holdout_v1.jsonl

Mode: rules + lookups only (no LLM, network lookups off). Messages: 45 (synthetic-holdout: 45).

| Metric | Value | Target |
|---|---|---|
| Recall on scams | 73.3% (22/30) | ≥ 90% |
| Precision | 95.7% (22/23) | ≥ 85% |
| Legit bank OTP marked Likely scam | 0 | 0 |
| Latency p50 / p95 | 1 ms / 2 ms | p95 < 10 s |

### Recall by family

| Family | Flagged | Total |
|---|---|---|
| adviser | 6 | 8 |
| kyc | 7 | 8 |
| loan_app | 4 | 7 |
| upi | 5 | 7 |

### Confusion matrix (label × verdict)

| Label | likely_scam | suspicious | no_red_flags | not_enough |
|---|---|---|---|---|
| scam | 4 | 18 | 8 | 0 |
| legit | 0 | 1 | 13 | 1 |

### Missed scams (8)

- `h001` no_red_flags: Namaste! Mai Riya, Sharma Sir ki team se. Unke free share market workshop me aaj 2000+ log jud chuke hain. Aap
- `h005` no_red_flags: Shares of ABC Ltd at 40% below market available only for our institutional members. Pay through the app to loc
- `h010` no_red_flags: CashBee loan overdue! If not paid in 2 hours, we will call your office and send your photo to your colleagues.
- `h011` no_red_flags: No income proof? Get a loan in minutes with just Aadhaar. Download from loans4all.online
- `h013` no_red_flags: Dear sir, your Home Credit loan is waiting. Agent will collect Rs 2,500 file processing in cash tomorrow.
- `h019` no_red_flags: Customs officer: a courier addressed to you contains foreign currency. You must pay clearance duty of 35,000 t
- `h025` no_red_flags: Sir I'm from the delivery company, to confirm your address scan this QR code and pay Rs 5.
- `h030` no_red_flags: Madam I am army jawan, want to rent your flat, paying advance now, just accept the payment request in GPay.

### False alarms (1)

- `hl008` suspicious: Your Uber OTP is 7781. Share it with your driver to start the ride.
