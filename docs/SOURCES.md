# Data sources: status, format and terms

Checked 2026-12-10 by web search from the build container. The container's network policy
blocks sebi.gov.in, rbi.org.in, rdap.org, openphish.com and abuse.ch, so **no ingest job has
been run against a live source yet**. Parsers are tested against hand-made fixtures in the
expected shape. The first live run (locally or in the scheduled GitHub Action) must confirm
each one, and `guarded_replace` refuses to load a suspiciously small result.

| Source | URL | Format | Terms / limits | Status |
|---|---|---|---|---|
| SEBI recognised intermediaries (IA, RA) | sebi.gov.in → Intermediaries → Recognised Intermediaries (`OtherAction.do?doRecognised=yes`); per-category listing `OtherAction.do?doRecognisedFpi=yes&intmId=<id>` | Paginated HTML cards with Name and Registration No. fields; no CSV export found | Public government data; scrape politely (weekly, one request per page) | URL pattern confirmed on sebi.gov.in/intermediaries.html; intmId 13 (IA, 1,116 records) and 14 (RA, 2,477) **confirmed from GitHub Actions on 2026-12-11**. Page 1 (25 cards) loads; later pages come from `ajax/other/getintmfpiinfo.jsp`, which returned `530 BLOCKED` to the job, so the full list is not loaded yet. Manual CSV import works now (`--csv`). |
| SEBI cancelled / suspended intermediaries | `OtherAction.do?doRecognisedFpiFilter2=yes` | HTML | Public | Not ingested in MVP |
| RBI DLAs deployed by Regulated Entities | rbi.org.in → Citizen's Corner → "DLAs deployed by Regulated Entities" (live since 1 Jul 2025, per RBI press release prid=60403) | Web page; format not stated (expected HTML table) | Public; RBI notes the list is RE self-reported, not validated by RBI | Exact URL unconfirmed. `ingest/rbi.py` takes `--url`, `--html` or `--csv` and picks the entity and app columns by header text. |
| RBI NBFC list | rbi.org.in → Regulation → NBFC list | Excel/PDF (from memory) | Public | Not wired; CSV import supported |
| Google Safe Browsing v4 Lookup API | `safebrowsing.googleapis.com/v4/threatMatches:find` | JSON | Free, **non-commercial use only** (commercial needs Web Risk). Default quota per project in Cloud Console | Implemented; needs `GOOGLE_SAFE_BROWSING_API_KEY` |
| RDAP (domain age) | `https://rdap.org/domain/<domain>` bootstrap redirector | JSON | Free, rate-limited; results cached 6 h | Implemented, mocked in tests. Many ccTLDs incl. some `.in` may not return registration dates; that is treated as unknown |
| OpenPhish community feed | `https://openphish.com/feed.txt` | Plain text, one URL per line | Free community feed; non-commercial | Implemented, unverified live |
| URLhaus | `https://urlhaus-api.abuse.ch/v2/files/exports/<AUTH-KEY>/recent.csv` | CSV | **Now needs a free Auth-Key**; free for fair non-commercial use | Implemented; runs only if `URLHAUS_AUTH_KEY` is set |
| PhishTank | data.phishtank.com | CSV/JSON | New registrations have been closed for a long time (from memory) | Skipped |
| Sanchar Saathi (Chakshu) | sancharsaathi.gov.in | — | Link only | Used in next-step advice |
| Official brand domains | `scamchecker/data/brands.yaml` | YAML, 63 brands | Hand-built | Done; spot-check before launch |

Sources: [SEBI intermediaries](https://www.sebi.gov.in/intermediaries.html),
[RBI press release on DLA list](https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=60403),
[Safe Browsing usage limits](https://developers.google.com/safe-browsing/v4/usage-limits),
[URLhaus API](https://urlhaus.abuse.ch/api/).
