"""Task 4: measure every detector family on every problem type.

Evaluation data: Apr-Dec 2023 (the reference was fitted on Jan-Feb). From each month we take evenly spaced
5,000-row batches in arrival order.

"Clean" batches: raw batches minus the rows carrying pre-existing problems found in profiling that are the
SAME kind we inject and that a clean definition can state without any detector: content duplicates,
closed < created, coordinates outside NYC, ZIP not matching its dominant borough. Other genuine issues
(near-duplicate repeat calls, odd pairs, PII) stay in, so false alarms there partly reflect real data.
We also report each detector's alert rate on fully raw batches.

Row-level metrics: detection = injected rows flagged (for duplicates: pairs with either member flagged);
false-alarm rate = flagged rows / rows in clean batches.
Batch-level (a, b, c, g): detection = corrupted batches with an alert for that problem; false alarm =
clean batches with such an alert.

    python -m project_b.evaluate [--months 4 5 ...] [--per-problem 10] [--llm]
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd

from . import reference
from .config import RESULTS, settings
from .detectors import llm_review, rules, stats
from .detectors.common import BATCH_LEVEL, PROBLEMS
from .inject import inject
from .llm import METER
from .schema import NYC_BBOX, parse_ts

FAMILIES = {"rule": rules.DETECTORS, "stat": stats.DETECTORS}


def clean_pool(b: pd.DataFrame, ref) -> pd.DataFrame:
    keep = ~b.drop(columns=["unique_key"]).astype(str).duplicated()
    cr, cl = parse_ts(b["created_date"]), parse_ts(b["closed_date"])
    keep &= ~(cl < cr)
    (la0, la1), (lo0, lo1) = NYC_BBOX["lat"], NYC_BBOX["lon"]
    keep &= b["latitude"].isna() | (b["latitude"].between(la0, la1) & b["longitude"].between(lo0, lo1))
    maj = b["incident_zip"].map(ref.zip_major)
    keep &= maj.isna() | (maj == b["borough"]) | ~b["borough"].isin(set(ref.zip_major.values()))
    return b[keep].reset_index(drop=True)


def eval_batches(months, per_month: int) -> list[pd.DataFrame]:
    from .schema import load_month

    out = []
    for m in months:
        bs = reference.batches(load_month(m))
        idx = np.linspace(0, len(bs) - 1, per_month).round().astype(int)
        out += [bs[i] for i in sorted(set(idx))]
    return out


def flagged(alerts, problem) -> set:
    s = set()
    for a in alerts:
        if a.problem == problem:
            s |= set(a.rows)
    return s


def any_alert(alerts, problem) -> bool:
    return any(a.problem == problem for a in alerts)


def score_detection(problem, truth, flags: set, alerts) -> tuple[float, int, int]:
    """Returns (detected_fraction, n_truth_units, false_positive_rows)."""
    if problem in BATCH_LEVEL:
        return float(any_alert(alerts, problem)), 1, 0
    if problem in ("e", "f"):
        pairs = truth.detail["pairs"]
        members = {x for p in pairs for x in p}
        hit = sum(1 for p in pairs if p[0] in flags or p[1] in flags)
        return hit / max(1, len(pairs)), len(pairs), len(flags - members)
    return len(flags & truth.rows) / max(1, len(truth.rows)), len(truth.rows), len(flags - truth.rows)


def run_local(raw: list[pd.DataFrame], clean: list[pd.DataFrame], ref, per_problem: int, rate: float) -> dict:
    res = {}
    for fam, D in FAMILIES.items():
        for p, fn in D.items():
            fa_rows = fa_batches = rows_total = 0
            raw_rows = raw_batches = 0
            t_total = 0.0
            explains = []
            for b in clean:
                t0 = time.perf_counter()
                al = fn(b, ref)
                t_total += time.perf_counter() - t0
                rows_total += len(b)
                fa_rows += len(flagged(al, p))
                fa_batches += any_alert(al, p)
                explains += [a.explain_score() for a in al]
            for b in raw:
                al = fn(b, ref)
                raw_rows += len(flagged(al, p))
                raw_batches += any_alert(al, p)
            det, units, fp = [], 0, 0
            for s in range(per_problem):
                base = clean[s % len(clean)]
                cb, truth = inject(base, p, ref, rate=rate, seed=1000 + s)
                t0 = time.perf_counter()
                al = fn(cb, ref)
                t_total += time.perf_counter() - t0
                rows_total += len(cb)
                d, n, f = score_detection(p, truth, flagged(al, p), al)
                det.append(d)
                units += n
                fp += f
                explains += [a.explain_score() for a in al]
            res[(fam, p)] = {
                "family": fam, "problem": p, "detection": round(float(np.mean(det)), 4),
                "detection_min": round(float(np.min(det)), 4),
                "false_alarm_batches": f"{fa_batches}/{len(clean)}",
                "false_alarm_row_rate": round(fa_rows / max(1, sum(len(b) for b in clean)), 5),
                "fp_rows_in_corrupted": fp, "raw_alert_batches": f"{raw_batches}/{len(raw)}",
                "raw_alert_row_rate": round(raw_rows / max(1, sum(len(b) for b in raw)), 5),
                "rows_per_s": round(rows_total / max(t_total, 1e-9)), "cost_per_m_rows_usd": 0.0,
                "explain": round(float(np.mean(explains)), 2) if explains else None,
            }
            print(fam, p, res[(fam, p)]["detection"], res[(fam, p)]["false_alarm_row_rate"], res[(fam, p)]["false_alarm_batches"], flush=True)
    return res


def run_llm(clean: list[pd.DataFrame], ref, rate: float, n_batches: int = 3, n_clean_batches: int = 10) -> dict:
    s = settings()
    res = {}
    rng = np.random.default_rng(0)
    for p in PROBLEMS:
        METER.calls.clear()
        if p in BATCH_LEVEL:
            det, fa, invalid = [], [], 0
            for k in range(5):
                cb, truth = inject(clean[k % len(clean)], p, ref, rate=rate, seed=1000 + k)
                al, meta = llm_review.review_batch(cb, tag=f"batch_{p}_{k}")
                invalid += meta["invalid_output"]
                det.append(any_alert(al, p))
            for k in range(n_clean_batches):
                al, meta = llm_review.review_batch(clean[(k + 7) % len(clean)], tag=f"clean_{k}")
                invalid += meta["invalid_output"]
                fa.append(any_alert(al, p))
            calls = METER.calls
            res[("llm", p)] = {"family": "llm", "problem": p, "detection": round(float(np.mean(det)), 4),
                               "false_alarm_batches": f"{sum(fa)}/{len(fa)}", "false_alarm_row_rate": None,
                               "mode": "batch review: 40 sampled rows + dtypes", "invalid_outputs": invalid}
            per_row_cost = sum(c.cost_usd for c in calls) / (len(calls) * 5000)
        else:
            det_units, hit_units, clean_rows, clean_flag, any_flag = 0, 0, 0, 0, 0
            dropped = {"unknown_row": 0, "unverified_evidence": 0}
            explains = []
            for k in range(n_batches):
                cb, truth = inject(clean[k % len(clean)], p, ref, rate=rate, seed=1000 + k)
                if p in ("e", "f"):
                    pairs = truth.detail["pairs"][:20]
                    pos = {x for pr in pairs for x in pr}
                else:
                    pairs = None
                    pos = set(sorted(truth.rows)[:40])
                neg = set(rng.choice(np.setdiff1d(cb.index, list(truth.rows | pos)), size=60, replace=False))
                sub = cb.loc[sorted(pos | neg)]
                sub = sub.sort_values(["complaint_type", "incident_address", "created_date"], na_position="last")
                al, meta = llm_review.review_rows(sub, tag=f"rows_{p}_{k}")
                for kk, v in meta["dropped"].items():
                    if kk == "examples":
                        dropped.setdefault("examples", []).extend(v[: 3 - len(dropped.get("examples", []))])
                    else:
                        dropped[kk] = dropped.get(kk, 0) + v
                fl = flagged(al, p)
                allfl = set().union(*[set(a.rows) for a in al]) if al else set()
                if pairs is not None:
                    det_units += len(pairs)
                    hit_units += sum(1 for a_, b_ in pairs if a_ in fl or b_ in fl)
                else:
                    det_units += len(pos)
                    hit_units += len(fl & pos)
                clean_rows += len(neg)
                clean_flag += len(fl & neg)
                any_flag += len(allfl & neg)
                explains += [a.explain_score() for a in al]
            calls = METER.calls
            rows_reviewed = n_batches * 100
            per_row_cost = sum(c.cost_usd for c in calls) / max(1, sum(25 for _ in calls))
            res[("llm", p)] = {"family": "llm", "problem": p, "detection": round(hit_units / max(1, det_units), 4),
                               "false_alarm_row_rate": round(clean_flag / max(1, clean_rows), 4),
                               "false_alarm_any_code_row_rate": round(any_flag / max(1, clean_rows), 4),
                               "dropped_by_guardrail": dropped, "mode": "row review: 25 rows/call",
                               "explain": round(float(np.mean(explains)), 2) if explains else None,
                               "rows_reviewed": rows_reviewed}
        lat = sorted(c.latency_s for c in calls)
        rows_per_call = 5000 if p in BATCH_LEVEL else 25
        res[("llm", p)].update({
            "calls": len(calls), "latency_p50_s": round(lat[len(lat) // 2], 2),
            "cost_per_m_rows_usd": round(per_row_cost * 1e6, 2),
            "rows_per_s": round(8 * rows_per_call / max(1e-9, float(np.median(lat)))),  # 8 concurrent calls
            "model": s.model,
        })
        print("llm", p, res[("llm", p)]["detection"], res[("llm", p)].get("false_alarm_row_rate"), res[("llm", p)]["cost_per_m_rows_usd"], flush=True)
    return res


def main(months, per_month: int, per_problem: int, rate: float, with_llm: bool) -> dict:
    ref = reference.load()
    raw = eval_batches(months, per_month)
    clean = [clean_pool(b, ref) for b in raw]
    print(f"{len(raw)} raw batches, clean pool keeps {sum(map(len, clean)) / sum(map(len, raw)):.1%} of rows", flush=True)
    res = run_local(raw, clean, ref, per_problem, rate)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "detectors_local.json").write_text(json.dumps([v for v in res.values()], indent=1, default=str), encoding="utf-8")
    if with_llm:
        res.update(run_llm(clean, ref, rate))
    out = {"months": months, "batches": len(raw), "batch_size": reference.BATCH, "injection_rate": rate,
           "per_problem_corrupted_batches": per_problem,
           "results": [v for v in res.values()]}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "detectors.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, nargs="+", default=list(range(4, 13)))
    ap.add_argument("--per-month", type=int, default=4)
    ap.add_argument("--per-problem", type=int, default=10)
    ap.add_argument("--rate", type=float, default=0.02)
    ap.add_argument("--llm", action="store_true")
    a = ap.parse_args()
    main(a.months, a.per_month, a.per_problem, a.rate, a.llm)
