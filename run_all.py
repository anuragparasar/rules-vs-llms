"""Reproduce every reported number (Projects A and B) with one command.

    python run_all.py           # cached Gemini answers in .llm_cache/: no Vertex cost, identical numbers
    python run_all.py --fresh   # re-query Vertex AI Gemini (~USD 6 for A, ~USD 1.6 for B)

Project B downloads the 2023 NYC 311 data on first run (~3.2M rows, 20-30 min).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent

if __name__ == "__main__":
    extra = sys.argv[1:]
    for script in ("run_all_a.py", "run_all_b.py"):
        print(f"\n==== {script} ====", flush=True)
        if subprocess.run([sys.executable, script, *extra], cwd=ROOT).returncode:
            sys.exit(1)
