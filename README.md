# Rules vs LLMs: take-home

| | Code | Results |
|---|---|---|
| Project A: income-tax engine | `project_a/` | [RESULTS_A.md](RESULTS_A.md) |
| Project B: data-quality checks | `project_b/` | [RESULTS_B.md](RESULTS_B.md) |
| Both | | [DECISION_MATRIX.md](DECISION_MATRIX.md) · [AI_USAGE.md](AI_USAGE.md) |

## Setup
```bash
pip install -r requirements.txt
gcloud auth application-default login
cp .env.example .env   # set GOOGLE_CLOUD_PROJECT (or rely on `gcloud config get-value project`)
```
Python 3.10+ (developed on 3.14). LLM: Gemini 2.5 Flash on Vertex AI.

## Reproduce every number
```bash
python run_all.py          # both projects; cached Gemini answers in .llm_cache/ (free, identical numbers)
python run_all.py --fresh  # re-query Vertex AI
python run_all_a.py        # Project A only
python run_all_b.py        # Project B only (downloads 2023 NYC 311 data on first run, ~20-30 min)
```

## Try Project A
```bash
python -m project_a.chat                 # free text -> clarifying questions -> tax under both regimes
python -m project_a.chat --llm-explain   # adds a Gemini summary behind the number guardrail
```

## Layout
```
project_a/
  rules/fy*.yaml            (a) numbers + clause per rule;  engine.py  hand-coded logic, strict FY lookup
  rule_text/fy*.md          rule digest read by (b) and compiled by (c)
  impl_llm_runtime.py       (b) Gemini computes tax per request
  compiled/                 (c) compile -> review -> hash-pinned sandboxed run; raw LLM output kept for audit
  parser/                   LangGraph: guard -> extract -> validate -> clarify(interrupt) -> compute -> explain
  guardrails.py, llm.py     PII/injection/grounding/output/code guards; Vertex client with cost meter + cache
  tests/, bench/            oracle, 224 + 220 cases, 50 descriptions, official-calculator sheet; Tasks 3-5
project_b/
  data/fetch.py             NYC 311 2023 from NYC Open Data -> data/raw/ (git-ignored)
  schema.py, reference.py   data contract; Jan-Feb baselines and lookup tables
  profile.py                Task 1: real issues in all 3.2M rows
  inject.py                 Task 2: 12 corruption types with exact ground truth
  detectors/                rules.py, stats.py, llm_review.py (Task 3)
  evaluate.py, pipeline.py  Task 4 measurements; Task 5 hybrid pipeline
  tests/                    318 offline tests
results/                    every JSON the RESULTS files quote
```
