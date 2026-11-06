# Project A: reproduced numbers

## Task 4: FY 2024-25 structured suite

| Implementation | Rupee-exact | Deterministic (10 runs) | Latency p50 / p95 | Cost per 1,000 req | Every rupee traced to a clause |
|---|---|---|---|---|---|
| a_rules | 224/224 (100.0%) | yes | 0.047 / 0.077 ms | $0.0 | 100.0% |
| b_llm_runtime | 191/224 (85.27%) | NO | 18828 / 34573 ms | $14.5361 | 97.77% |
| c_compiled | 224/224 (100.0%) | yes | 0.024 / 0.037 ms | $0.0 | 100.0% |

## Plain-language parser (50 descriptions)

- complete descriptions answered rupee-exact: 27/28 (over-asked: 1)
- ambiguous descriptions where the expected clarifying question was asked: 22/22 (guessed instead: 0)
- determinism: [{'id': 'NL01', 'distinct_outputs_in_10_runs': 1}, {'id': 'NL02', 'distinct_outputs_in_10_runs': 1}, {'id': 'NL03', 'distinct_outputs_in_10_runs': 1}, {'id': 'NL04', 'distinct_outputs_in_10_runs': 1}, {'id': 'NL05', 'distinct_outputs_in_10_runs': 1}]
- extraction LLM: {'calls': 50, 'latency_p50_s': 2.36, 'latency_p95_s': 3.31, 'avg_tokens_in': 1469, 'avg_tokens_out': 385, 'cost_per_1000_usd': 1.403}

## Task 5: law change (FY 2025-26)

- stale / a_rules (strict FY lookup): correct 0/220, loud 220, silent wrong 0
- stale / c_compiled (strict FY lookup): correct 0/220, loud 220, silent wrong 0
- stale / a_rules (caller falls back to FY 2024-25): correct 54/220, loud 0, silent wrong 166
- stale / c_compiled (caller falls back to FY 2024-25): correct 54/220, loud 0, silent wrong 166
- stale / b_llm_runtime (rule text FY 2024-25): correct 13/60, loud 4, silent wrong 43
- updated / a_rules: correct 220/220, loud 0, silent wrong 0
- updated / c_compiled: correct 220/220, loud 0, silent wrong 0
- updated / b_llm_runtime (rule text FY 2025-26): correct 47/60, loud 3, silent wrong 10
