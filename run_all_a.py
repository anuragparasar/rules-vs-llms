"""Reproduce every Project A number with one command:

    python run_all_a.py            # uses cached Gemini responses in .llm_cache/ (no cost, same numbers)
    python run_all_a.py --fresh    # re-queries Vertex AI Gemini (costs ~USD 6, numbers will move slightly)

Writes results/*.json and results/summary_project_a.md.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"


def sh(*args):
    print("$", " ".join(args), flush=True)
    r = subprocess.run([sys.executable, *args], cwd=ROOT)
    if r.returncode:
        sys.exit(r.returncode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    fresh = ["--fresh"] if a.fresh else []

    data = ROOT / "project_a" / "tests" / "data"
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.glob("cases_*.json")}
    sh("-m", "project_a.tests.generate_cases")
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.glob("cases_*.json")}
    assert before == after or not before, "test cases changed on regeneration"

    sh("-m", "pytest", "project_a/tests", "-q", "-p", "no:warnings")

    from project_a.bench import benchmark, law_change, parser_eval

    if a.fresh:
        import project_a.llm as llm_mod
        orig = llm_mod.generate
        llm_mod.generate = lambda *x, **k: orig(*x, **{**k, "fresh": True})

    bench = benchmark.run("2024-25", b_cases=None, det_n=5, workers=8, fresh=a.fresh)
    pe = parser_eval.evaluate()
    (RESULTS / "parser_eval.json").write_text(json.dumps(pe, indent=1), encoding="utf-8")
    stale = law_change.main("stale", 60)
    upd = law_change.main("updated", 60)

    lines = ["# Project A: reproduced numbers", "", "## Task 4: FY 2024-25 structured suite", "", benchmark.table(bench), "",
             "## Plain-language parser (50 descriptions)", "",
             f"- complete descriptions answered rupee-exact: {pe['complete_rupee_exact']}/{pe['complete_cases']} "
             f"(over-asked: {pe['complete_over_asked']})",
             f"- ambiguous descriptions where the expected clarifying question was asked: "
             f"{pe['clarify_asked_expected']}/{pe['clarify_cases']} (guessed instead: {pe['clarify_guessed_instead']})",
             f"- determinism: {pe['determinism']}", f"- extraction LLM: {pe['llm_extract']}", "",
             "## Task 5: law change (FY 2025-26)", ""]
    for phase in (stale, upd):
        for k, v in phase.items():
            if isinstance(v, dict):
                lines.append(f"- {phase['phase']} / {v['impl']}: correct {v['correct']}/{v['n']}, "
                             f"loud {v['loud_failures']}, silent wrong {v['silent_wrong']}")
    (RESULTS / "summary_project_a.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    _ = fresh


if __name__ == "__main__":
    main()

