# AI usage

## Project A: income-tax engine

### Tools
| Tool | Used for |
|---|---|
| Claude Code (Claude Opus) | Wrote most of the code: engine, oracle, case generator, LangGraph graph, guardrails, benchmarks; drafted these docs |
| Gemini 2.5 Flash via Vertex AI | Part of the system under test: fact extraction, implementation (b), compiling rule text into Python for (c) |

I reviewed and can explain every file. The tax law (slabs, limits, clause references) was checked against the
Income-tax Act and the Finance Acts, not taken on trust from either model.

### Where the AI was wrong, and how it was caught

**1. Gemini's compiled rules (implementation c): three silent bugs across two compiles, all caught by the edge-case suite.**
- FY 2024-25, compile #1: surcharge band table shifted by one (`(5000000, 0.00), (10000000, 0.10) ...`), so income over
  50L paid 0% surcharge. 41/224 wrong, no error raised. Caught by `compiler test`; fixed in review.
- FY 2025-26 recompile: `amount.quantize(Decimal('10'))` looks like "round to 10" but rounds to the rupee, because
  `Decimal('10')` has exponent 0. It broke s.288A/B rounding and the 87A cliff in law that had *not* changed. Caught by the
  ±1 / ±10 rupee threshold cases; the code read as correct.
- Same recompile: surcharge marginal relief ignored the lower band's surcharge. Caught by the 1 Cr / 2 Cr / 5 Cr cases.

**2. Claude Code (coding assistant).**
- First engine draft rounded every fractional line item to the nearest Rs 10 for display (wrong: cess of 500.08 would
  show as 500, not the rupee). Caught on read-through before running tests; replaced with a display-only `to_rupee`.
- The out-of-scope regex missed "sold some shares"; found by running real conversations through the graph (Gemini
  caught it, the regex didn't). Widened the pattern and added a unit test.
- First traceability run reported 0% for both LLM implementations. Not a model failure: the rule text had no clause IDs
  for subtotal steps, so the models wrote "N/A". Fixed the rule text (added `[STEP-n]` and `[s.17(1)]`) so the metric is fair.

Lesson: the independent oracle + hand-computed goldens + boundary sweep caught every one of these. Review by reading
alone would have missed the `quantize` bug.


## Project B: data-quality checks

### Tools
| Tool | Used for |
|---|---|
| Claude Code (Claude Opus) | Wrote most of the code (downloader, profiler, injector, 36 detectors, evaluation, pipeline) and drafted these docs |
| Gemini 2.5 Flash via Vertex AI | Part of the system under test: the LLM reviewer (family c) and the hybrid pipeline's confirmation step |

### Where the AI was wrong, and how it was caught

1. **Claude, pandas 3 null comparison (real bug, silently weakened a detector).** Near-duplicate and exact-duplicate
   comparisons used `.astype(str)`, which in pandas 3 keeps missing values as NaN, and NaN ≠ NaN. Two identical rows with
   any null field compared as different, so the near-duplicate rule capped at ~85% recall. Caught by a unit test asserting
   that injected duplicate pairs are identical (`test_mixed_truth_survives_insertions`); fixed with a null-safe `as_str`.
   After the fix the rule reached 100%.
2. **Claude, my own LLM guardrail was too strict three times.** The evidence check (an LLM finding must quote values that
   exist in the row) first rejected `field: value` quotes, then quoted JSON field names, then Python-dict quotes. At one point
   it threw away 224 correct findings, which made Gemini look worse than it was. Caught by printing the dropped examples:
   they were real injected mismatches. Fixed and covered by parametrised tests.
3. **Gemini, runaway generation.** One batch review produced a 105k-character repeated string, so the JSON was invalid and
   the evaluation crashed. Fixed with `max_output_tokens` and by counting invalid outputs as reviewer failures
   (4 of 33 batch reviews).
4. **Gemini, confident false facts.** It flagged ZIP 11378 as "inconsistent with QUEENS" (Maspeth is in Queens) and did not
   see "status Open + 'observed no evidence'" as a contradiction. This is why the LLM is only a confirmation step for (j).
5. **Claude, harness bugs found by tests.** The injector returned numpy strings that broke `strftime`. The lat/lon rule
   crashed when the type-change corruption turned longitude into strings (now: every detector must survive every corruption,
   288 tests). Duplicate scoring counted the original instead of the copy when the copy landed first (now scored as pairs).
