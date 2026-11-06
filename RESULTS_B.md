# Project B: Data-quality checks. Results

Every number below is reproduced by `python run_all.py` (raw JSON in `results/`; LLM answers cached in
`.llm_cache/`, `--fresh` re-queries). LLM: **Gemini 2.5 Flash on Vertex AI**, temperature 0, thinking off,
structured output. Total Gemini spend for everything in this file: **322 calls, USD 1.58**.

Data: NYC 311 Service Requests created in 2023, **3,224,723 rows** (matches the SODA API count), 21 columns,
kept as the raw published strings. Reference (baselines, lookup tables) = **Jan-Feb**. Evaluation = **Apr-Dec**
(36 batches of 5,000 rows in arrival order, 4 per month). Nothing is tested on the data it was fitted on.

## 1. Real quality problems in the raw 2023 data (Task 1)

`python -m project_b.profile` (full year, streamed). Counts are rows; examples are real `unique_key`s in `results/profile.json`.

| Finding | Rows | What it is |
|---|---|---|
| **DHS publishes "Closed" with no closed_date** | **20,137** of 20,251 such rows | Starts June 2023: DHS null closed_date 0% (Apr) → 4.6% (Jun) → 64% (Sep-Dec). A live regression in one agency's feed, exactly problem type (g). The statistical null-spike detector found it on its own (§2). |
| closed_date earlier than created_date | 4,313 | 89% are **DOT "Street Light Condition"**, closed exactly 1-5 whole days before creation (e.g. 56426495: created 2023-01-03 09:34, closed 2022-12-30 09:34). Looks like work-date back-dating, not random noise. |
| resolution_action_updated_date before created_date | 72,731 | Mostly truncated to midnight or the hour (00:16:58 created, 00:00:00 updated). |
| Rows identical to another except unique_key | 20,111 (0.62%) | Exact duplicate requests under new keys. |
| closed_date == created_date (instant closure) | 62,611 | Plausible for auto-closed duplicates; flagged for review, not as an error. |
| Phone-number pattern in resolution text | 108,678 | **Agency contact numbers inside standard templates** ("please call (212) 676…"), not personal data. Naive PII regex = 108k false alarms. |
| Email pattern in resolution text | 4,621 | Agency addresses in templates, again not personal data. |
| descriptor null | 39,318 | 81% of DHS rows have no descriptor (by design of that agency's form). |
| latitude/longitude null | 48,579 | DOT has 15% missing coordinates. |
| ZIP vs borough disagreement | 1,614 | Includes **Marble Hill**: ZIP 10463 is mostly BRONX but 1,584 rows are legally MANHATTAN. A hard lookup rule calls these errors; they are correct. |
| complaint_type case variants | 9 types | `HEAT/HOT WATER` vs `Heat/Hot Water`, `PLUMBING` vs `Plumbing`: taxonomy drift that splits dashboard groups. |
| borough not one of five | 5,994 | "Unspecified". |
| open_data_channel_type = UNKNOWN | 7.86% | Placeholder value. |

Not present in 2023: lat/lon outside NYC or swapped, duplicate unique_keys, closed dates in the future.

## 2. Detectors: every problem × every family (Tasks 2-4)

Injector (`project_b/inject.py`) writes each of the 12 problems into clean batches at **2% of rows** (batch-level
problems corrupt the batch). 10 corrupted batches per problem per family; LLM: 3 batches per row problem (40 corrupted +
60 clean rows each, 25 rows/call) and 5 corrupted + 10 clean batches per batch problem (40 sampled rows + dtypes per call).

"Clean" = raw batch minus rows with pre-existing problems of the injected kinds that need no detector to define
(content duplicates, closed<created, out-of-NYC coordinates, ZIP ≠ dominant borough). 99.4% of rows survive. Other genuine
issues stay in, so "false alarms" on (f), (g), (j), (k), (l) include some real problems (DHS, see §1).

| Problem | Rule | Statistical | LLM review | Winner |
|---|---|---|---|---|
| a. Renamed/dropped column | **100%**, 0/36 FA | 100%, 0/36 FA (matches columns by content: "'lat' looks like 'latitude' 0.81") | 0% (sees 40 rows, not the contract) | **rule** (stat to suggest the mapping) |
| b. Type change | **100%**, 0/36 | 100%, 0/36 | 60% | **rule** |
| c. Date format switch | **100%**, 0/36 | 100%, 0/36 | 100%, 1/10 FA | **rule** |
| d. Lat/lon swapped | **100%**, 0.000% | 99.3%, 0.001% | 97.5%, 0% | **rule** |
| e. Exact duplicates | **100%**, 0.000% (0.64% of raw rows are real dups) | 100%, 0% | 83%, 0% | **rule** |
| f. Near-duplicates | **100%**, 0.56% rows | **0%**: genuine repeat calls are 9.9% ± 10.2% of every batch, so a 2% injection is invisible | 88%, 1.7% | **rule** (FA = real repeat calls) |
| g. Null spike in one agency | 100%, **36/36 batches** (static 50% threshold violated by real feeds) | **100%**, 28/36: **22 are the real DHS incident**, 6 drift | 20%, 3/10 | **stat** |
| h. Closed < created | **100%**, 0% (0.10% of raw rows are real) | 86.7%: learned floor is -4 days *because the reference itself contains the DOT back-dating* | 100%, 0% | **rule** |
| i. ZIP vs borough | **100%**, 0% (but flags Marble Hill as wrong) | 97.7%, 0% (probability keeps Marble Hill) | 83%, 1.1% | **rule** (stat if multi-borough ZIPs matter) |
| j. Complaint ↔ descriptor | 100%, **2.25% rows** (seasonal pairs unseen in Jan-Feb) | 82.8%, 0.52% | 75.8%, 0% | **hybrid**: rule proposes, LLM confirms (§3) |
| k. Resolution ↔ status | 39.9%, **7.8% rows** (keywords: "is being addressed" is normal for Closed) | **79.0%**, 0.07% (P(status \| template)) | 81.7%, 0% | **stat** |
| l. PII in free text | 100%, **3.8% rows** (agency phone numbers) | **100%**, 0.18% (text deviates from every known template + unseen proper nouns) | 77.5%, 0% | **stat** |

Cost, speed and explanation (all problems):

| | Rule | Statistical | LLM review |
|---|---|---|---|
| Cost per 1M rows | $0 (CPU only) | $0 (CPU only) | **$158-285** per row-level problem (row review); ~$1.1 for batch review of 40 sampled rows |
| Throughput (this laptop, 1 process) | 88k-27M rows/s (schema checks are O(columns)) | 33k-1.7M rows/s | **28-76 rows/s** with 8 concurrent calls; p50 latency 2.7-7.3 s per call |
| Explanation (0-4 rubric: location, evidence, deterministic, reason) | 4.0: names rule, row, values | 4.0: cites probability / z-score vs baseline | 3.0: fluent reason, quoted evidence, **non-deterministic** |
| Guardrail events | | | 4 of 33 unique batch reviews returned invalid JSON (one a runaway 105k-char string, before the output cap); 29 row findings dropped because the quoted evidence was not in the row |

## 3. Hybrid pipeline (Task 5)

`project_b/pipeline.py`. Stage 1 rules on every row → stage 2 statistics per batch → stage 3 LLM **only** on rows the
cheaper stages flagged, with **one verdict per distinct pattern** (same complaint/descriptor or template/status), not
per row. Schema, type or format failures (a, b, c) **quarantine** the batch: row checks on renamed or unparsable columns
are blind (lat/lon swap detection fell to 83% in such batches), so the batch is held, not half-checked.

Mixed batches: all 8 row problems at 0.5% each at once, plus a batch-level problem in 4 of 12 batches; 12 clean batches.

| | Rules + stats only | **+ LLM confirms (j) only** (shipped) | + LLM confirms (j), (k), (l) |
|---|---|---|---|
| Row detection in published batches | d e h i j 100%, f 99.4%, l 99.4%, k 79% | same, except **j 64%** | j 51%, k 58%, l 73% |
| Batch problems a, b, c, g | 100% | 100% | 100% |
| False-alarm rows on clean batches | 2.58% | **0.77%** | 0.61% |
| Clean batches with a (j) alert | 12/12 | **0/12** | 0/12 |
| Rows sent to the LLM | 0 | 0.84% | 1.38% |
| LLM cost per 1M rows | $0 | **$1.42** | $2.72 |
| Local throughput | 54k rows/s | 52k rows/s | 52k rows/s |

Measured lesson: an LLM **confirmation** step is only worth it where the cheap detector over-fires and the LLM agrees with
true flags. That holds for (j) (rule over-fires on unseen seasonal pairs; LLM confirms most true ones). It fails for (k) and
(l): the LLM vetoed true flags ("status Open + 'observed no evidence'" did not read as a contradiction to it) and cut recall
by 20-27 points for 0.17 points of FA. In production, LLM-rejected (j) alerts go to a weekly review digest rather than
being dropped, so the 36% of true (j) flags it rejects are delayed, not lost.

## 4. Scale design: 50M rows/day, 120 customers, different schemas (Task 6)

| | Today (measured) | At 50M rows/day |
|---|---|---|
| Rules + stats | 52k rows/s per process | 50M / 52k ≈ **16 CPU-minutes/day**; a 5M-row peak hour = 1.4k rows/s → one core. ~$1/day of compute |
| LLM, row review of everything | $158-285 per M rows per problem | **$8k-14k per day** and 7-20 days of wall clock at 8 concurrent calls: not viable |
| LLM, shipped hybrid (confirm j only, per-pattern) | $1.42 per M rows, 0.84% of rows | ≈ **$71/day**; with a **cross-batch verdict cache** keyed by (customer, complaint_type, descriptor), repeated unseen pairs are judged once, so after warm-up this trends to a few dollars a day |
| Latency added | ~0.1 s per 5k batch locally; LLM ~3 s per call, parallel | Publish clean rows immediately; hold quarantined batches; LLM confirmation runs async and only annotates (j) alerts |

What changes at that scale:
1. **Per-customer contracts, not one schema.** 120 schemas means a column-mapping config per customer. Use the
   *statistical* column matcher (problem a) plus an LLM to **draft** the mapping at onboarding, reviewed by a human,
   exactly like Project A's "LLM drafts the rules, people approve, rules run". The LLM never sits in the row path.
2. **Rolling, per-customer baselines.** Jan-Feb tables went stale: rule (j) false alarms rose to 2.25% by the second half of
   the year, and the DHS shift would become "normal" if baselines retrain blindly. Use trailing windows with a frozen
   "last known good" copy, and alert on baseline changes themselves.
3. **Don't learn from dirty data.** The duration floor learned −4 days because the reference contained the DOT back-dating.
   Contract facts (closed ≥ created) stay rules; statistics only where no crisp rule exists.
4. **Cross-batch state.** Duplicates and near-duplicates across batches need a keyed store (rolling hash set / Bloom filter
   per customer, 7-day window) instead of the per-batch self-join.
5. **Alert budget.** Aggregate alerts per (customer, problem, pattern) per day. A detector that fires on every batch
   (rule g at 36/36) carries no information and is disabled or re-thresholded per customer.
6. **PII stays in-region.** Redaction and PII detection use the template-novelty statistic. Only the rare flagged rows
   reach the LLM, on the customer's own Vertex project; none of the shipped LLM steps need raw PII.

## 5. Limitations
- Injected corruptions are my models of each problem; real occurrences can look different (the real DHS spike was
  `closed_date`, which the injector also covers, but at 70% rather than a gradual ramp).
- "Clean" batches still contain genuine issues of types f, g, j, k, l, so their false-alarm rates are upper bounds.
- LLM numbers come from small samples (120 rows × 3 batches per row problem; 15 calls per batch problem) and one model
  (Gemini 2.5 Flash, thinking off); a thinking budget would raise cost and probably recall.
- Thresholds for the statistical detectors were set once on March data (neither reference nor evaluation).
- The explanation score is a 4-point rubric I defined (location, evidence, determinism, reason), not a user study.
