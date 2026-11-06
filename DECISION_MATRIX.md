# Decision matrix

One row per component. "Measurement" is the number that decided it; all are reproduced by `python run_all.py`.

## Project A: income-tax engine

| Component | Choice | Measurement that justifies it | Trade-off accepted |
|---|---|---|---|
| Free-text → facts (English, Hinglish, lakh/k/monthly, CTC) | **LLM** (Gemini 2.5 Flash, structured output, thinking off) | 27/28 complete descriptions exact, 22/22 ambiguous ones asked, 0 guesses, 5×10 runs deterministic, $1.40 / 1k, p50 2.4 s | Non-zero cost and latency; output is untrusted until grounded |
| Accepting each extracted value | **Rule**: verbatim-quote + number match | Turns hallucinated amounts into questions (`test_hallucinated_amount_triggers_question_not_guess`) | Rejects number words ("thirty-two"), so the user is asked again |
| Whether to ask a clarifying question | **Rule**: re-run engine under each unknown | Asks age at 11L, not at 3.5L; skips city when rent − 10% binds (NL39, NL37, NL42) | Needs the engine to be fast (0.05 ms, so it is) |
| Question wording | **Rule** (templates) | No numbers invented; auditable | Less conversational |
| HRA metro city | **Rule** (closed list, Rule 2A) | Legal list of 4 cities; Bangalore/Gurgaon/Pune are 40% | none |
| CTC vs gross, out-of-scope income, contradictions, ranges | **Hybrid**: LLM detects, rule decides to ask | 22/22 clarify cases | One over-ask (NL19) |
| PII / injection / length | **Rule** | PAN, Aadhaar, phone, email redacted before Vertex; injection flagged; user text fenced as data | Regex can miss novel PII formats |
| Tax computation | **Rule** (YAML numbers + Python logic, Decimal) | 224/224 vs LLM 191/224 (28 silent), deterministic vs not, 0.05 ms vs 18.8 s, $0 vs $14.54 / 1k | Someone must hand-maintain YAML each Budget |
| Clause traceability | **Rule**: every config block must carry `clause` or the engine refuses to load | 100% of line items cited, from config not self-report | Citations are as good as the person writing them |
| Explanation | **Rule** (table), optional **hybrid** prose | Output guard rejects any LLM number not in the result | Prose not benchmarked |
| Missing FY | **Rule**: strict lookup, raise | 220/220 loud failures instead of 166/220 silent | Service is down for a new FY until rules land (correct behaviour) |
| Budget update | **Hybrid, offline**: human edits YAML, LLM may draft | Config: 220/220 first time. LLM recompile: 167/220 with 2 silent regressions in unchanged law | Human time per Budget (minutes) |
| LLM at query time for computing tax | **Rejected** | 85.3%, non-deterministic, 28/33 errors silent, 19 s, $14.54 / 1k; with stale text, 43/60 silently wrong | n/a |
| LLM-compiled rules as the runtime | **Rejected as the update path**, kept as an experiment | 100% after review, but each compile had a different silent bug (183/224, 167/220) and a full re-review per Budget | n/a |

## Project B: data-quality checks

One row per check, labelled rule / statistical / LLM / hybrid, with the measurement that decided it
(`results/detectors.json`, `results/pipeline_*.json`; Apr-Dec 2023, 2% injection, 10 batches per problem).

| Check | Choice | Measurement that justifies it | Trade-off accepted |
|---|---|---|---|
| a. Renamed / dropped column | **Rule** (contract) → quarantine batch; stat matcher suggests the new name | Rule 100%, 0/36 FA; LLM 0% (can't see the contract from 40 rows) | Contract must be maintained per customer |
| b. Type change | **Rule** → quarantine | 100%, 0/36; LLM 60% | none |
| c. Date format switch | **Rule** (ISO regex per row) → quarantine | 100%, 0/36, names the first bad row; LLM 100% but 1/10 FA | none |
| d. Lat/lon swapped | **Rule** (NYC bounding box) | 100%, 0% FA; stat 99.3%; LLM 97.5% at $215/M rows | Box is NYC-specific: per-customer geography |
| e. Exact duplicates | **Rule** (content hash) | 100%, 0% on clean; found 20,111 real duplicates in 2023 | Cross-batch dups need a keyed store at scale |
| f. Near-duplicates | **Rule** (same address & type, every other field identical, ≤5 min) | 100% vs stat 0% (real repeat calls are 9.9% ± 10.2% of rows); 0.56% FA = genuine repeat callers | FA rows are real repeat requests, routed to a digest, not paged |
| g. Null spike in one agency | **Statistical** (z-score vs per-agency baseline) | 100%; found the real DHS closed_date regression (22 of 28 alerting clean batches); static 50% rule fires on 36/36 batches | Baselines need rolling windows (6/36 alerts were drift) |
| h. Closed before created | **Rule** | 100%, 0%; stat 86.7% because it learned the DOT back-dating as normal | none |
| i. ZIP vs borough | **Rule** (ZIP table); add a multi-borough exception list (recommended, not yet built) | 100%, 0% on clean; but 0.074% of raw rows flagged include ~1.6k correct Marble Hill rows. Stat 97.7% handles multi-borough ZIPs without a list | Exception list maintenance |
| j. Complaint ↔ descriptor | **Hybrid**: rule (allowed pairs) proposes → LLM confirms, one verdict per pair | Rule 100% but 2.25% FA (seasonal pairs); with LLM: clean batches alerting 12/12 → 0/12, FA 2.58% → 0.77% overall, $1.42 per M rows; recall 100% → 64% (rejections go to digest) | Delayed (not lost) alerts for LLM-rejected pairs |
| k. Resolution ↔ status | **Statistical** (P(status \| template)) | 79%, 0.07% FA; keyword rule 40% / 7.8% FA; LLM confirmation cut recall to 58% | 21% missed: contradictions in templates never seen with any status |
| l. PII in free text | **Statistical** (template novelty + unseen proper nouns) | 100%, 0.18% FA; regex 3.8% FA (108k agency phone numbers); LLM confirm cut recall to 73% | New legitimate templates raise a few FAs until baselines roll |
| LLM row review of everything | **Rejected** | $158-285 per M rows per problem, 28-76 rows/s → $8k-14k/day and days of latency at 50M rows/day | n/a |
| LLM at onboarding (column mapping draft) | **LLM, offline, human-approved** | Stat matcher already 100% on renames; LLM only drafts the 120 customer mappings, never in the row path | Review effort per customer |
