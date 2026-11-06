"""Reproduce every Project B number with one command.

    python run_all_b.py           # downloads 2023 data if missing (~3.2M rows, ~200 MB parquet), cached LLM answers
    python run_all_b.py --fresh   # also re-queries Vertex AI Gemini (~USD 1-2)

Writes results/profile.json, detectors.json, pipeline_*.json and results/summary_project_b.md.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent


def sh(*args):
    print("$", " ".join(args), flush=True)
    if subprocess.run([sys.executable, *args], cwd=ROOT).returncode:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    sh("-m", "project_b.data.fetch")
    sh("-m", "pytest", "project_b/tests", "-q", "-p", "no:warnings")
    if a.fresh:
        import project_b.llm as llm_mod
        orig = llm_mod.generate
        llm_mod.generate = lambda *x, **k: orig(*x, **{**k, "fresh": True})
    from project_b import evaluate, pipeline, profile, report

    profile.run()
    evaluate.main(list(range(4, 13)), per_month=4, per_problem=10, rate=0.02, with_llm=True)
    for mode in ("off", "confirm", "confirm_all"):
        pipeline.evaluate(mode=mode)
    print(report.write())
    _ = json


if __name__ == "__main__":
    main()


