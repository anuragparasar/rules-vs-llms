# Project A: Income-tax engine. Results

Every number below is reproduced by `python run_all.py` (raw JSON in `results/`).
LLM: **Gemini 2.5 Flash on Vertex AI** (`global`), temperature 0. Responses are cached in `.llm_cache/`,
so the command reproduces these exact figures without re-billing; `--fresh` re-queries.
Prices: USD 0.30 / 1M input tokens, USD 2.50 / 1M output tokens (thinking tokens bill as output).

## 1. Test suite (Task 1)

| Suite | Cases | How expected values were produced |
|---|---|---|
| FY 2024-25 structured | **224** | independent oracle (`tests/oracle.py`, Fractions, hard-coded law, no shared code with the engine) |
| FY 2025-26 structured | **220** | same oracle, Finance Act 2025 rates |
| Hand-computed golden | 19 + 8 | worked by hand (arithmetic in comments of `generate_cases.py`); generation **fails** if the oracle disagrees |
| Official calculator | 30 cases × 2 regimes | keyed into the Income Tax Department's Advance calculator (Act 1961, AY 2025-26) on 2026-11-06: **56/60 match to the rupee**, 4 differ by ≤ Rs 5 only because the portal skips s.288A/288B rounding (§1a) |
| Plain-language | **50** | English, Hinglish, monthly figures, CTC, birth year, ranges, contradictions, injection, PII |

Edge cases: every slab boundary at -10/-1/0/+1/+10/+5000 for each regime and age band, ages 59/60/79/80,
the old-regime 87A cliff (5,00,000 vs 5,00,010), the new-regime 87A marginal-relief zone, every surcharge
threshold (50L/1Cr/2Cr/5Cr) with marginal relief, 80C/80CCD(1B)/80D/24(b) caps at cap-1/cap/cap+1,
every branch of the HRA `min()`, metro vs non-metro, deductions larger than gross total income, and zero salary.

### 1a. Cross-check against the official calculator

`tests/data/official_checks.csv` holds the 19 hand-computed goldens plus 11 edge cases (slab ±1, ages 59/65/82,
87A marginal relief, old-regime 87A cliff, surcharge at 50L / 2Cr / 5Cr with marginal relief, 80C over cap, HRA).
`test_official_checks.py` enforces every row.

| Outcome | Regime results |
|---|---|
| Identical to the rupee | **56 / 60** |
| Differ only by statutory rounding | 4: G07 & 095 old (portal 13,002 vs ours 13,000), 008 old (59,798 vs 59,800), 129 new (1,90,97,003.75 vs 1,90,97,000) |
| Disagree on law | **0** |

Every case that exercises marginal relief matched exactly: 87A new regime (G02, 086) and surcharge at 50L, 2Cr
and 5Cr including the 37% band (G14, 118, 129 old).

What the portal does **not** verify, so it rests on the oracle and hand goldens:
- **s.288A / 288B rounding.** The portal prints unrounded tax; the Act rounds total income and tax payable to Rs 10.
- **HRA formula.** The portal takes salary already net of exemptions, so HRA cases were keyed as gross − our exemption.
- **Deduction caps.** The portal *rejects* 80C above 1.5L and home-loan interest above 2L (deduction becomes 0), and
  *doesn't cap* 80D at all: G19's Rs 60,000 senior premium gave 49,920, against 52,000 with the legal Rs 50,000 cap.
  Capped amounts were keyed; the engine applies caps itself.

## 2. Comparison (Task 4), FY 2024-25, 224 cases

| | (a) Hand-coded rules | (b) LLM at query time | (c) LLM-compiled, reviewed |
|---|---|---|---|
| **Rupee-exact (both regimes)** | **224/224 (100%)** | 191/224 (85.3%) | **224/224 (100%)** |
| Wrong answers that passed b's guardrails (silent) | 0 | **28 of 33** | 0 |
| **Deterministic, 10 runs same input** | yes | **no**: 1 of 5 inputs gave 6 different totals in 10 runs (5/10 right) | yes |
| Latency p50 / p95 | 0.05 / 0.08 ms | **18.8 / 34.6 s** | 0.02 / 0.04 ms |
| Cost per 1,000 requests | $0 | **$14.54** (2,513 in / 5,513 out tokens) | $0 (one-time compile $0.045) |
| Every rupee traced to a clause | 100%, clause from config | 97.8% cite a valid ID, but the clause is self-reported and 28 cited answers were wrong | 100% valid IDs (weaker: slab tax cites `STEP-4`, not `SLAB-*`) |
| First-pass accuracy before human review | n/a | n/a | compile #1: **183/224**; compile #2: 224/224 |

Where (b) failed: surcharge edges 22/40, old-regime slab edges 34/40, new-regime slab edges 25/30, super-senior 7/10.
Typical failure modes: skipping s.288B rounding (`83199` instead of `83200`), applying the 87A rebate one rupee
past the limit, and getting surcharge marginal relief wrong. Only 5 of the 33 wrong answers tripped the internal
consistency guard; the rest were well-formed JSON with valid clause IDs and a wrong number.

### Plain-language front end (Task 3), 50 descriptions

| Metric | Result |
|---|---|
| Complete descriptions → rupee-exact tax with **no** question asked | **27/28** (1 over-ask: NL19 asked about "term insurance" the user said was inside LIC) |
| Ambiguous / incomplete descriptions → expected clarifying question asked | **22/22** |
| Ambiguous descriptions where the system guessed instead of asking | **0** |
| Determinism (5 descriptions × 10 runs) | 1 distinct output each |
| Extraction latency p50 / p95 | 2.36 s / 3.31 s |
| Extraction cost per 1,000 turns | $1.40 (thinking disabled) |

Guardrails that produced these numbers (all deterministic, all unit-tested in `tests/test_guardrails.py`):
- **Grounding**: every extracted value carries a verbatim quote. Code checks the quote exists in the *user's* text and the
  value equals a number in it (×1 or ×12, or their sum). Anything else becomes a "please type the number" question.
- **Ask only if it matters**: unknown age, metro status, senior parents/spouse are tried under every possibility in the
  engine; a question is asked only if the tax changes (NL39 at 3.5L asks nothing; NL37 at 11L asks age; NL42's
  rent − 10% binds, so the city isn't asked).
- **Closed lists are rules, not LLM**: HRA metro = Delhi/Mumbai/Kolkata/Chennai lookup (Bangalore, Gurgaon, Pune → 40%).
- **CTC, out-of-scope income (capital gains, freelance, let-out property), contradictions, ranges ("10-12 lakh")** → ask.
- **Input**: 2,000-char cap, PAN/Aadhaar/phone/email redacted before the LLM sees text, injection phrases flagged;
  user text is fenced as data, and the LLM can only fill a schema, never a number the user sees.
- **Output**: the LLM never produces a rupee figure. Optional LLM prose (`--llm-explain`) is rejected and replaced by the
  table if it contains any number not in the computed result.

## 3. The law changes (Task 5): FY 2025-26, Finance Act 2025

Change: new-regime slabs 4/8/12/16/20/24L and s.87A rebate up to 12L / Rs 60,000 (marginal relief continues).
Old regime, standard deduction, surcharge and cess unchanged.

**Before updating** (what happens to FY 2025-26 requests on last year's code):

| | Result on FY 2025-26 cases | Failure type |
|---|---|---|
| (a) / (c) strict FY lookup (shipped behaviour) | 0/220, **220 exceptions** (`RulesMissing` / `NotReviewed`) | loud |
| (a) / (c) if a caller falls back to last year's rules | 54/220 right, **166 wrong** | **silent** |
| (b) given last year's rule text | 13/60 right, 4 flagged, **43 wrong** (36 equal to old-law tax exactly) | **silent** |

**Updating** (wall-clock is for an AI-assisted edit, so read it alongside diff size and review burden):

| | What changed | Time | Diff | First result | After review |
|---|---|---|---|---|---|
| (a) rules | new `rules/fy2025_26.yaml`, **no code change** | 19 s | +25/-20 config lines (9 numbers, rest citations) | **220/220** | n/a |
| (b) LLM runtime | new `rule_text/fy2025_26.md` | 16 s | +15/-14 text lines | 47/60, **10 silent wrong** | cannot be reviewed: every answer is new |
| (c) LLM-compiled | recompile whole module + review | 2 m 07 s (83 s compile) | **318-line module rewritten** for a 2-rule change | **167/220** | 220/220 after 2 hand fixes |

What broke in (c), all **silent** and all in law that did **not** change:
1. `_round_to_nearest_ten` became `amount.quantize(D('10'))`, which rounds to the *rupee* (`D('10')` has exponent 0). It
   breaks s.288A/B everywhere and moved the old-regime 87A cliff. It reads correctly; only the edge suite caught it.
2. Surcharge marginal relief compared against tax-at-threshold *without* the lower band's surcharge, under-collecting
   above 1 Cr / 2 Cr / 5 Cr. (Compile #1 for FY 2024-25 had a different surcharge bug: band table shifted by one.)

Takeaway: a Budget is a small, local diff to numbers. Config absorbs it with zero code risk. Re-compiling with an LLM
turns a 9-number change into a 318-line review, and regenerated **unchanged** logic is where the bugs came back.

## 4. Final design for 100,000 users (Task 6)

```
 user text ──► [RULE] input guard ──► [LLM] fact extraction ──► [RULE] grounding + validation ──► [RULE] tax engine ──► [RULE] explanation
              cap, PII redact,        Gemini 2.5 Flash,          quote must exist, number must       YAML per FY, Decimal,     line items + clause
              injection flag,         structured output,         match; ask-only-if-it-matters;      strict FY lookup         per rupee; optional
              out-of-scope detect     thinking off               metro lookup; CTC/OOS/contradict.          ▲                 [HYBRID] LLM prose
                                             ▲                           │ questions (templates)            │                  behind number guard
                                             └──── LangGraph interrupt ◄─┘                                  │
                                                                                         [HYBRID] Budget pipeline (offline)
```

| Component | Label | Why (measured) |
|---|---|---|
| Understanding free text, Hinglish, monthly/lakh/CTC phrasing | **LLM** | Rules cannot cover phrasing variety; LLM extraction scored 27/28 exact, 22/22 asked when it should, 0 guesses, deterministic, $1.40 / 1k, 2.4 s |
| Accepting an extracted value | **Rule** | Quote-grounding makes an LLM hallucination a question, not a wrong rupee |
| Deciding *whether* to ask | **Rule** | Engine re-run under each unknown: zero cost, asks only when tax changes |
| Clarifying-question wording | **Rule** (templates) | Exact, auditable, no number invented |
| HRA metro classification | **Rule** | Closed legal list; a common LLM/human error (Bangalore ≠ metro) |
| Tax computation | **Rule** (config + code) | 100% vs 85.3%; deterministic vs not; 0.05 ms vs 19 s; $0 vs $14.54 / 1k; 28 silent errors avoided |
| Explanation | **Rule**, optional **hybrid** | Clause-cited table is the audit trail; LLM prose allowed only if every number in it is in the result |
| Annual Budget update | **Hybrid, offline** | Human edits YAML (an LLM may *draft* the YAML diff from the Finance Act; never runs at query time) |

Cost at 100k users (≈2 extraction turns each in filing season): ~200k Gemini calls ≈ **$280 total**. Running the
computation through the LLM instead would add ≈ $2,900 and ≈ 15% wrong answers, most of them silent.

### Keeping it correct through the next Budget
1. **Strict FY lookup, no fallback.** A missing FY raises; it never silently uses last year's rules (166/220 wrong otherwise).
2. **Tests before rules.** Update the independent oracle and hand-compute ~8 goldens from the Finance Act first; the
   generator re-derives every threshold edge from the new slabs automatically.
3. **Edit config, not code.** Expect a numbers-only diff; anything structural (a new relief) is a code change with its own tests.
4. **Cross-check 30 cases** against the department's calculator once it is updated for the new year
   (done for FY 2024-25: 56/60 exact, 4 rounding-only, 0 disagreements on law).
5. **Shadow run.** Compute old-FY vs new-FY for the same inputs and review the distribution of deltas; anything that
   moved where the Budget did not touch is a bug (this would have flagged both compiled regressions).
6. If LLM help is wanted, use it to **draft the YAML diff** (small, reviewable). Never regenerate the engine.

## 5. Limitations (stated honestly)
- The official calculator could not check HRA, deduction caps or s.288A/B rounding (see §1a); those rest on the
  oracle plus 27 hand-computed goldens. FY 2025-26 was not cross-checked against the portal.
- Rule text for the LLM implementations is a curated digest of the Act and Finance Acts, not verbatim statute text.
- Scope assumptions: resident individual; age is taken at 31 March. Professional tax, employer NPS 80CCD(2), 80D
  preventive check-up / uninsured-senior medical expenditure, and 80TTA/80TTB are not modelled.
- Ages written as words ("thirty-two") are not grounded, so the system asks for the number (safe, slightly annoying).
- `--llm-explain` prose is implemented with an output guard but was not benchmarked.
- The compiled modules' reviewer was this assistant on the author's behalf; the author should read both diffs
  (`compiled/generated/*.as_generated.txt` vs `*.py`) before the defence.
