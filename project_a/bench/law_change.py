"""Task 5: the FY 2025-26 law change, applied to all three implementations.

phase "stale": run each implementation on FY 2025-26 cases BEFORE updating it.
    a / c strict  : requested FY has no rules -> must fail LOUDLY (exception)
    a / c misroute: a caller that silently falls back to last year's rules (common bug) -> silent wrong answers
    b             : fed last year's rule text with this year's facts -> what does the LLM do?
phase "updated": the same after each implementation was updated.

    python -m project_a.bench.law_change stale
    python -m project_a.bench.law_change updated
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from .. import engine, impl_llm_runtime
from ..compiled import compiler
from ..llm import METER
from ..models import TaxInput
from .benchmark import RESULTS, load_cases

FY = "2025-26"


def _strided(cases, n):
    return cases[:: max(1, len(cases) // n)][:n]


def run_local(name: str, fn, cases) -> dict:
    loud = silent = ok = 0
    examples = []
    for c in cases:
        try:
            got = fn(c["input"])
        except Exception as e:  # noqa: BLE001
            loud += 1
            if len(examples) < 2:
                examples.append({"id": c["id"], "error": repr(e)[:160]})
            continue
        if got == (c["expected"]["old"], c["expected"]["new"]):
            ok += 1
        else:
            silent += 1
            if len(examples) < 4:
                examples.append({"id": c["id"], "tags": c["tags"], "got": got, "exp": [c["expected"]["old"], c["expected"]["new"]]})
    return {"impl": name, "n": len(cases), "correct": ok, "loud_failures": loud, "silent_wrong": silent, "examples": examples}


def engine_fn(force_fy=None):
    def f(d):
        r = engine.compute(TaxInput(**{**d, "fy": force_fy or d["fy"]}))
        return (r.old.total_tax, r.new.total_tax)
    return f


def compiled_fn(force_fy=None):
    def f(d):
        fn = compiler.load(force_fy or d["fy"])
        return (fn(dict(d), "old")["total_tax"], fn(dict(d), "new")["total_tax"])
    return f


def run_b(cases, rules_fy: str, workers=8) -> dict:
    METER.calls.clear()

    def one(c):
        try:
            ans, meta = impl_llm_runtime.compute(TaxInput(**c["input"]), rules_fy=rules_fy)
            return c, ans, meta, None
        except Exception as e:  # noqa: BLE001
            return c, None, None, repr(e)[:160]

    with ThreadPoolExecutor(workers) as pool:
        res = list(pool.map(one, cases))
    ok = silent = loud = 0
    old_law_answers = 0
    examples = []
    for c, ans, meta, err in res:
        if err:
            loud += 1
            continue
        got = (ans.old.total_tax, ans.new.total_tax)
        if got == (c["expected"]["old"], c["expected"]["new"]):
            ok += 1
            continue
        stale = engine.compute(TaxInput(**{**c["input"], "fy": "2024-25"}))
        old_law_answers += got == (stale.old.total_tax, stale.new.total_tax)
        if meta["guard"]["ok"]:
            silent += 1
        else:
            loud += 1
        if len(examples) < 5:
            examples.append({"id": c["id"], "tags": c["tags"], "got": got, "exp": [c["expected"]["old"], c["expected"]["new"]],
                             "guard": meta["guard"]["issues"][:2]})
    return {"impl": f"b_llm_runtime (rule text FY {rules_fy})", "n": len(cases), "correct": ok,
            "loud_failures": loud, "silent_wrong": silent, "wrong_answers_matching_old_law": old_law_answers,
            "cost": METER.summary("impl_b"), "examples": examples}


@contextmanager
def pre_update_world():
    """Reproduce the state before FY 2025-26 was added: rule file and compiled module hidden."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "rules").mkdir()
        shutil.copy(engine.RULES_DIR / "fy2024_25.yaml", tmp / "rules")
        (tmp / "gen").mkdir()
        shutil.copy(compiler.GEN_DIR / "fy2024_25.py", tmp / "gen")
        m = json.loads(compiler.MANIFEST.read_text(encoding="utf-8"))
        (tmp / "manifest.json").write_text(json.dumps({"2024-25": m["2024-25"]}), encoding="utf-8")
        saved = engine.RULES_DIR, compiler.GEN_DIR, compiler.MANIFEST
        engine.RULES_DIR, compiler.GEN_DIR, compiler.MANIFEST = tmp / "rules", tmp / "gen", tmp / "manifest.json"
        engine.load_rules.cache_clear()
        try:
            yield
        finally:
            engine.RULES_DIR, compiler.GEN_DIR, compiler.MANIFEST = saved
            engine.load_rules.cache_clear()


def main(phase: str, b_n: int) -> dict:
    cases = load_cases(FY)
    b_cases = _strided(cases, b_n)
    out = {"phase": phase, "fy": FY}
    if phase == "stale":
        with pre_update_world():
            out["a_strict"] = run_local("a_rules (strict FY lookup)", engine_fn(), cases)
            out["c_strict"] = run_local("c_compiled (strict FY lookup)", compiled_fn(), cases)
        out["a_misrouted"] = run_local("a_rules (caller falls back to FY 2024-25)", engine_fn("2024-25"), cases)
        out["c_misrouted"] = run_local("c_compiled (caller falls back to FY 2024-25)", compiled_fn("2024-25"), cases)
        out["b_stale_text"] = run_b(b_cases, rules_fy="2024-25")
    else:
        out["a"] = run_local("a_rules", engine_fn(), cases)
        out["c"] = run_local("c_compiled", compiled_fn(), cases)
        out["b"] = run_b(b_cases, rules_fy=FY)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"law_change_{phase}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["stale", "updated"])
    ap.add_argument("--b-n", type=int, default=60)
    a = ap.parse_args()
    res = main(a.phase, a.b_n)
    for k, v in res.items():
        if isinstance(v, dict):
            print(k, {kk: vv for kk, vv in v.items() if kk not in ("examples", "cost")})
