# Manual test script (Stage 4)

Run against the real bot after setting `TELEGRAM_BOT_TOKEN` and starting
`uv run python -m scamchecker.adapters.telegram_bot`. Tick each row on a phone.
The same 12 conversations also run automatically in `tests/test_manual_script.py` against
a fake Telegram server, so a failure there means the manual run will fail too.

| # | You send | Expect |
|---|---|---|
| 1 | `/start` | Welcome text listing what the bot checks, says it never calls anything "safe", lists /help /privacy /delete |
| 2 | `/help` | Usage, /check and /report explained, 1930 helpline |
| 3 | Forward an SMS: "Dear customer your SBI account will be blocked today. Update PAN at http://sbi-pan.xyz" | 🔴 Likely scam, reasons mention the lookalike SBI link and KYC, "What to do" with 1930, buttons 👍 👎 🚩 |
| 4 | Tap 👎 Wrong on that reply | Toast "Thanks…", the 👍/👎 buttons disappear, 🚩 stays |
| 5 | "Sir I sent Rs 3000 by mistake to your Google Pay, please return the money" | 🟠 Suspicious or 🔴, reason about money sent by mistake, UPI next step |
| 6 | "Your OTP for login is 482913. Do not share it with anyone. -SBI" | Not 🔴 (genuine bank OTP must never be "Likely scam") |
| 7 | `rahul.sharma@okaxis` (bare UPI ID) | ⚪ Not enough to judge (unless it was reported before) |
| 8 | Reply `/check` to message 5 | Same verdict as message 5 |
| 9 | Tap 🚩 Report as scam on message 3's verdict | "Thanks for reporting…", saved items count, 1930 and Sanchar Saathi |
| 10 | A 4,500-character message | "too long" reply with the limit |
| 11 | A sticker or a voice note | "I can check text, screenshots and photos of QR codes. Voice notes and videos aren't supported yet…" |
| 11a | A screenshot of a scam SMS (e.g. a KYC or electricity-bill message) | Same verdict as the pasted text, plus "I read this from your image" |
| 11b | A photo of a UPI QR code with the caption "scan to receive cashback" | "Likely scam", and a line "UPI payment QR: scanning it sends ₹… from your account to …" |
| 12 | `/delete` | "Done. I erased N stored records…"; sending `/delete` again says nothing stored |

Also check: `/privacy` text, typing indicator while checking, 21st check in an hour gets the
rate-limit reply.
