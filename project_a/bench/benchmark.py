"""Task 4: measure all three implementations on the same structured test suite.

Metrics per implementation: rupee-exact accuracy (both regimes must match), determinism
(10 runs on the same input), latency, cost per 1,000 requests, clause traceability.
LLM responses are cached under .llm_cache/ so re-running reproduces the reported numbers;
pass --fresh to re-query Gemini.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import engine, impl_llm_runtime
from ..compiled import compiler
from ..config import settings
from ..llm import METER
from ..models import TaxInput

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT.parent / "results"


def load_cases(fy: str) -> list[dict]:
    return json.loads((ROOT / "tests" / "data" / f"cases_fy{fy.replace('-', '_')}.json").read_text(encoding="utf-8"))


def _pct(sorted_vals, p):
    return sorted_vals[min(len(sorted_vals) - 1, int(len(sorted_vals) * p))]


def bench_local(name: str, fn, cases: list[dict], allowed_clause) -> dict:
    """fn(TaxInput) -> {"old": total, "new": total, "clauses_ok": bool}"""
    lat, correct, traced, fails = [], 0, 0, []
    for c in cases:
        inp = TaxInput(**c["input"])
        t0 = time.perf_counter()
        out = fn(inp)
        lat.append(time.perf_counter() - t0)
        ok = out["old"] == c["expected"]["old"] and out["new"] == c["expected"]["new"]
        correct += ok
        traced += out["clauses_ok"]
        if not ok:
            fails.append({"id": c["id"], "got": [out["old"], out["new"]], "exp": [c["expected"]["old"], c["expected"]["new"]]})
    det_inputs = cases[:: max(1, len(cases) // 10)][:10]
    distinct = [len({json.dumps(fn(TaxInput(**c["input"])), sort_keys=True, default=str) for _ in range(10)}) for c in det_inputs]
    lat.sort()
    return {
        "impl": name, "n": len(cases), "rupee_exact": correct, "accuracy_pct": round(100 * correct / len(cases), 2),
        "deterministic": all(d == 1 for d in distinct), "max_distinct_outputs_in_10_runs": max(distinct),
        "latency_p50_ms": round(1000 * _pct(lat, 0.5), 3), "latency_p95_ms": round(1000 * _pct(lat, 0.95), 3),
        "cost_per_1000_usd": 0.0, "traceable_pct": round(100 * traced / len(cases), 2), "fails": fails[:20],
    }


def run_engine(inp: TaxInput) -> dict:
    r = engine.compute(inp)
    return {"old": r.old.total_tax, "new": r.new.total_tax,
            "clauses_ok": all(li.clause for x in (r.old, r.new) for li in x.line_items)}


def make_compiled_runner(fy: str, allowed: set[str]):
    fn = compiler.load(fy)

    def run(inp: TaxInput) -> dict:
        d = inp.model_dump()
        out = {r: fn(dict(d), r) for r in ("old", "new")}
        return {"old": out["old"]["total_tax"], "new": out["new"]["total_tax"],
                "clauses_ok": all(li["clause"] in allowed for r in out.values() for li in r["line_items"])}
    return run


def bench_llm_runtime(cases: list[dict], fy: str, det_n: int, workers: int, fresh: bool, rules_fy: str | None = None) -> dict:
    METER.calls.clear()

    def one(args):
        c, sample = args
        try:
            ans, meta = impl_llm_runtime.compute(TaxInput(**c["input"]), rules_fy=rules_fy, sample=sample, fresh=fresh)
            return c, sample, ans, meta, None
        except Exception as e:  # noqa: BLE001 - schema failures count as errors
            return c, sample, None, None, repr(e)[:200]

    with ThreadPoolExecutor(workers) as pool:
        main = list(pool.map(one, [(c, 0) for c in cases]))
    correct = traced = errors = silent = loud = 0
    fails, lat = [], []
    by_tag: dict[str, list[int]] = {}
    for c, _, ans, meta, err in main:
        if err:
            errors += 1
            fails.append({"id": c["id"], "error": err})
            continue
        lat.append(meta["latency_s"])
        ok = ans.old.total_tax == c["expected"]["old"] and ans.new.total_tax == c["expected"]["new"]
        correct += ok
        traced += not any("unknown clause" in i for i in meta["guard"]["issues"])
        for t in c["tags"]:
            by_tag.setdefault(t, [0, 0])
            by_tag[t][0] += ok
            by_tag[t][1] += 1
        if not ok:
            if meta["guard"]["ok"]:
                silent += 1
            else:
                loud += 1
            fails.append({"id": c["id"], "tags": c["tags"], "got": [ans.old.total_tax, ans.new.total_tax],
                          "exp": [c["expected"]["old"], c["expected"]["new"]], "guard": meta["guard"]["issues"]})
    main_meter = METER.summary("impl_b")

    det_cases = cases[:: max(1, len(cases) // det_n)][:det_n] if det_n else []
    with ThreadPoolExecutor(workers) as pool:
        det = list(pool.map(one, [(c, s) for c in det_cases for s in range(10)]))
    det_rows = []
    for c in det_cases:
        answers = [(a.old.total_tax, a.new.total_tax) if a else ("error",) for cc, _, a, _, _ in det if cc["id"] == c["id"]]
        exp = (c["expected"]["old"], c["expected"]["new"])
        det_rows.append({"id": c["id"], "distinct": len(set(answers)), "correct_of_10": sum(a == exp for a in answers)})
    lat.sort()
    return {
        "impl": "b_llm_runtime", "model": settings().model, "n": len(cases), "rupee_exact": correct,
        "accuracy_pct": round(100 * correct / len(cases), 2), "errors": errors,
        "wrong_silent_guard_passed": silent, "wrong_flagged_by_guard": loud,
        "deterministic": all(d["distinct"] == 1 for d in det_rows), "determinism": det_rows,
        "latency_p50_ms": round(1000 * _pct(lat, 0.5)) if lat else None,
        "latency_p95_ms": round(1000 * _pct(lat, 0.95)) if lat else None,
        "cost_per_1000_usd": main_meter.get("cost_per_1000_usd"), "avg_tokens_in": main_meter.get("avg_tokens_in"),
        "avg_tokens_out": main_meter.get("avg_tokens_out"), "traceable_pct": round(100 * traced / max(1, len(cases) - errors), 2),
        "accuracy_by_tag": {t: f"{a}/{n}" for t, (a, n) in sorted(by_tag.items())}, "fails": fails[:40],
    }


def run(fy: str = "2024-25", b_cases: int | None = None, det_n: int = 5, workers: int = 8, fresh: bool = False) -> dict:
    cases = load_cases(fy)
    allowed = impl_llm_runtime.clause_ids(impl_llm_runtime.rule_text(fy))
    out = {"fy": fy, "a_rules": bench_local("a_rules", run_engine, cases, None),
           "c_compiled": bench_local("c_compiled", make_compiled_runner(fy, allowed), cases, allowed)}
    m = json.loads(compiler.MANIFEST.read_text(encoding="utf-8")).get(fy, {})
    out["c_compiled"]["one_time_compile_cost_usd"] = m.get("compile_cost_usd")
    b = cases if b_cases is None else cases[:: max(1, len(cases) // b_cases)][:b_cases]
    out["b_llm_runtime"] = bench_llm_runtime(b, fy, det_n, workers, fresh)
    statistics  # noqa: B018 - keep import for interactive use
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"benchmark_fy{fy.replace('-', '_')}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def table(out: dict) -> str:
    rows = ["| Implementation | Rupee-exact | Deterministic (10 runs) | Latency p50 / p95 | Cost per 1,000 req | Every rupee traced to a clause |",
            "|---|---|---|---|---|---|"]
    for k in ("a_rules", "b_llm_runtime", "c_compiled"):
        r = out[k]
        unit = "ms"
        rows.append(f"| {k} | {r['rupee_exact']}/{r['n']} ({r['accuracy_pct']}%) | {'yes' if r['deterministic'] else 'NO'} | "
                    f"{r['latency_p50_ms']} / {r['latency_p95_ms']} {unit} | ${r['cost_per_1000_usd']} | {r['traceable_pct']}% |")
    return "\n".join(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fy", default="2024-25")
    ap.add_argument("--b-cases", type=int, default=None, help="subsample for the LLM implementation (default: all)")
    ap.add_argument("--det-n", type=int, default=5)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()
    res = run(a.fy, a.b_cases, a.det_n, a.workers, a.fresh)
    print(table(res))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "fails"} for k, v in res.items() if isinstance(v, dict)}, indent=1))
