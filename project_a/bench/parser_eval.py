"""Evaluate the plain-language front end on the 50 descriptions.

complete cases: must NOT ask anything; extracted fields and final tax must be rupee-exact.
clarify cases : must ask, and the expected question key must be among those asked.
determinism   : the first N descriptions are re-run 10x with distinct samples.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..engine import compute
from ..llm import METER
from ..models import TaxInput
from ..parser.graph import TaxAssistant

DATA = Path(__file__).resolve().parent.parent / "tests" / "data" / "nl_descriptions.json"


def _run_one(case: dict, sample: int = 0) -> dict:
    bot = TaxAssistant()
    t0 = time.perf_counter()
    out = bot.start(f"{case['id']}-{sample}", case["text"], sample=sample)
    latency = time.perf_counter() - t0
    st = out["state"]
    keys = [q["key"] for q in st.get("questions") or []] if out["status"] == "need_info" else []
    return {"id": case["id"], "status": out["status"], "keys": keys, "tax_input": st.get("tax_input"),
            "flags": st.get("flags"), "latency_s": latency}


def _score(case: dict, r: dict) -> dict:
    row = {"id": case["id"], "kind": case["kind"], "status": r["status"], "asked": r["keys"]}
    if case["kind"] == "complete":
        got = r["tax_input"] or {}
        exp = case["expect"]
        bad = {k: (got.get(k), v) for k, v in exp.items() if got.get(k) != v}
        row["field_errors"] = bad
        row["over_asked"] = r["status"] == "need_info"
        if got and not bad:
            want = compute(TaxInput(**{**got, **exp}))
            have = compute(TaxInput(**got))
            row["tax_exact"] = (want.old.total_tax, want.new.total_tax) == (have.old.total_tax, have.new.total_tax)
        else:
            row["tax_exact"] = False
        row["pass"] = not row["over_asked"] and not bad and row["tax_exact"]
    else:
        row["asked_any"] = r["status"] == "need_info"
        row["asked_expected"] = any(k.split(":")[0] == e for k in r["keys"] for e in case["expect_keys"])
        row["guessed"] = r["status"] == "done"
        row["pass"] = row["asked_expected"]
    return row


def evaluate(determinism_n: int = 5, workers: int = 8) -> dict:
    cases = json.loads(DATA.read_text(encoding="utf-8"))
    METER.calls.clear()
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(_run_one, cases))
    rows = [_score(c, r) for c, r in zip(cases, results)]
    extract_meter = METER.summary("extract")

    det_cases = cases[:determinism_n]
    jobs = [(c, s) for c in det_cases for s in range(10)]
    with ThreadPoolExecutor(workers) as pool:
        det = list(pool.map(lambda cs: _run_one(*cs), jobs))
    det_rows = []
    for c in det_cases:
        outs = {json.dumps([d["status"], d["keys"], d["tax_input"]], sort_keys=True) for d in det if d["id"] == c["id"]}
        det_rows.append({"id": c["id"], "distinct_outputs_in_10_runs": len(outs)})

    comp = [r for r in rows if r["kind"] == "complete"]
    clar = [r for r in rows if r["kind"] == "clarify"]
    return {
        "n": len(rows),
        "complete_cases": len(comp),
        "complete_rupee_exact": sum(r["pass"] for r in comp),
        "complete_over_asked": sum(r["over_asked"] for r in comp),
        "clarify_cases": len(clar),
        "clarify_asked_expected": sum(r["asked_expected"] for r in clar),
        "clarify_guessed_instead": sum(r["guessed"] for r in clar),
        "determinism": det_rows,
        "latency_first_turn_p50_s": round(sorted(r["latency_s"] for r in results)[len(results) // 2], 2),
        "llm_extract": extract_meter,
        "rows": rows,
    }


if __name__ == "__main__":
    res = evaluate()
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1))
    for r in res["rows"]:
        if not r["pass"]:
            print("FAIL", r)
