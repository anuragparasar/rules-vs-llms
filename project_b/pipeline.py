"""Task 5: the hybrid data-quality pipeline.

    stage 1  rules   - every row, every batch          (cheap, deterministic, exact explanations)
    stage 2  stats   - per batch, against baselines    (catches what has no crisp rule)
    stage 3  LLM     - ONLY rows stage 2 flagged for semantic problems, to confirm and explain

PLAN maps each problem to the family that won it in Task 4 (see RESULTS_B.md). `llm_confirm` lists the
problems whose stage-2 flags are sent to the LLM; with mode="confirm" an alert survives only if the LLM
agrees, with mode="explain" the LLM only adds an explanation.

    python -m project_b.pipeline [--mode confirm|explain|off]
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd

from . import reference
from .config import RESULTS
from .detectors import llm_review, rules, stats
from .detectors.common import BATCH_LEVEL, PROBLEMS, Alert
from .evaluate import clean_pool, eval_batches, flagged
from .inject import inject
from .llm import METER

PLAN = {
    "a": "rule", "b": "rule", "c": "rule", "d": "rule", "e": "rule", "h": "rule", "i": "rule",
    "f": "rule", "j": "rule", "g": "stat", "k": "stat", "l": "stat",
}
LLM_CONFIRM = ("j",)  # measured: the LLM confirms true (j) flags but vetoes most true (k) and many (l) flags
MODES = {"off": (), "confirm": LLM_CONFIRM, "confirm_all": ("j", "k", "l")}
QUARANTINE = {"a", "b", "c"}  # schema/type/format failures block the whole batch: row checks would be blind
FAM = {"rule": rules.DETECTORS, "stat": stats.DETECTORS}


def pattern_keys(b: pd.DataFrame) -> dict:
    """Row -> key under which an LLM verdict can be reused. Free text that is not a known template is unique."""
    from .reference import template

    t = template(b["resolution_description"]) if "resolution_description" in b.columns else pd.Series("", index=b.index)
    ct = b.get("complaint_type", pd.Series("", index=b.index)).astype(object)
    ds = b.get("descriptor", pd.Series("", index=b.index)).astype(object)
    st = b.get("status", pd.Series("", index=b.index)).astype(object)
    has_digits_or_at = b.get("resolution_description", pd.Series("", index=b.index)).fillna("").str.contains(r"@|\d{3}", regex=True)
    return {r: (("row", r) if has_digits_or_at[r] else (str(ct[r]), str(ds[r]), t[r], str(st[r]))) for r in b.index}


def run(b: pd.DataFrame, ref, mode: str = "confirm") -> tuple[list[Alert], dict]:
    t0 = time.perf_counter()
    alerts: list[Alert] = []
    for p in PROBLEMS:
        try:
            alerts += FAM[PLAN[p]][p](b, ref)
        except Exception as e:  # noqa: BLE001 - a broken check is itself a data-quality alert, never a crash
            alerts.append(Alert(p, "error", f"Check '{p}' could not run on this batch: {type(e).__name__}: {e}"[:200],
                                evidence={"exception": type(e).__name__}))
    t_local = time.perf_counter() - t0
    llm_rows, llm_calls = 0, 0
    if mode != "off":
        confirm = MODES[mode]
        flagged_rows = sorted({r for a in alerts if a.problem in confirm for r in a.rows})
        # One LLM verdict per distinct pattern, not per row: rows sharing a (complaint, descriptor) pair or a
        # (resolution template, status) combination get the representative's verdict. PII is judged per row.
        key = pattern_keys(b)
        reps, members = {}, {}
        for r in flagged_rows:
            reps.setdefault(key[r], r)
            members.setdefault(reps[key[r]], []).append(r)
        to_check = sorted(reps.values())
        if to_check:
            rv, meta = llm_review.review_rows(b.loc[to_check], tag="pipeline")
            llm_rows, llm_calls = len(to_check), len(meta["calls"])
            agree = {(a.problem, m) for a in rv for r in a.rows for m in members.get(r, [r])}
            reasons = {(a.problem, m): a.message for a in rv for r in a.rows for m in members.get(r, [r])}
            kept = []
            for a in alerts:
                if a.problem not in confirm:
                    kept.append(a)
                    continue
                ok_rows = [r for r in a.rows if (a.problem, r) in agree]
                if ok_rows:
                    ev = dict(a.evidence)
                    ev["llm_reason"] = next((reasons[(a.problem, r)] for r in ok_rows if (a.problem, r) in reasons), None)
                    kept.append(Alert(a.problem, f"{a.family}+llm", a.message, rows=ok_rows, column=a.column, evidence=ev))
            alerts = kept
    return alerts, {"local_s": t_local, "llm_rows": llm_rows, "llm_calls": llm_calls}


ROW_PROBLEMS = ["d", "h", "i", "j", "k", "l", "e", "f"]  # e/f last: they insert rows


def mixed(b: pd.DataFrame, ref, seed: int, row_rate: float, batch_problem: str | None):
    """Inject every row-level problem at `row_rate`, plus optionally one batch-level problem."""
    """Truth is tracked through a hidden row id (`_rid`) so later insertions cannot shift earlier labels;
    the column is removed before any detector sees the batch."""
    b = b.copy()
    b["_rid"] = np.arange(len(b))
    truths = {}
    for k, p in enumerate(ROW_PROBLEMS):
        b, t = inject(b, p, ref, rate=row_rate, seed=seed * 100 + k)
        if p in ("e", "f"):  # copies carry the original's _rid: give them fresh ids
            new = sorted(t.rows)
            b.loc[new, "_rid"] = b["_rid"].max() + 1 + np.arange(len(new))
            t.detail["pairs"] = [(int(b.at[x, "_rid"]), int(b.at[y, "_rid"])) for x, y in t.detail["pairs"]]
        t.rows = {int(b.at[r, "_rid"]) for r in t.rows}
        truths[p] = t
    label = {int(r): i for i, r in zip(b.index, b["_rid"])}
    for t in truths.values():
        t.rows = {label[r] for r in t.rows}
        if "pairs" in t.detail:
            t.detail["pairs"] = [(label[x], label[y]) for x, y in t.detail["pairs"]]
    b = b.drop(columns="_rid")
    if batch_problem:
        b, t = inject(b, batch_problem, ref, seed=seed)
        truths[batch_problem] = t
    return b, truths


def evaluate(months=(4, 7, 10, 12), n_batches: int = 12, row_rate: float = 0.005, mode: str = "confirm") -> dict:
    from .evaluate import score_detection

    ref = reference.load()
    raw = eval_batches(list(months), 3)
    clean = [clean_pool(x, ref) for x in raw]
    METER.calls.clear()
    det = {p: [] for p in PROBLEMS}
    det_open = {p: [] for p in PROBLEMS}  # row-level detection in batches NOT quarantined by a/b/c
    quarantined = 0
    rows = 0
    llm_rows = 0
    t_local = 0.0
    cycle = ["a", None, "b", None, "c", None, "g", None]
    for s in range(n_batches):
        bp = cycle[s % len(cycle)]
        cb, truths = mixed(clean[s % len(clean)], ref, s, row_rate, bp)
        al, meta = run(cb, ref, mode)
        t_local += meta["local_s"]
        llm_rows += meta["llm_rows"]
        rows += len(cb)
        q = any(a.problem in QUARANTINE for a in al)
        quarantined += q
        for p, t in truths.items():
            d, _, _ = score_detection(p, t, flagged(al, p), al)
            det[p].append(d)
            if not q and p not in BATCH_LEVEL:
                det_open[p].append(d)
    fa_batches, fa_rows, clean_rows = {p: 0 for p in PROBLEMS}, 0, 0
    for b in clean[:n_batches]:
        al, meta = run(b, ref, mode)
        t_local += meta["local_s"]
        llm_rows += meta["llm_rows"]
        clean_rows += len(b)
        rows += len(b)
        allf = set().union(*[set(a.rows) for a in al if a.problem not in BATCH_LEVEL]) if al else set()
        fa_rows += len(allf)
        for p in PROBLEMS:
            fa_batches[p] += any(a.problem == p for a in al)
    llm_cost = sum(c.cost_usd for c in METER.calls)
    out = {
        "mode": mode, "plan": PLAN, "llm_confirm": list(MODES[mode]), "row_rate_per_problem": row_rate,
        "corrupted_batches": n_batches, "clean_batches": min(n_batches, len(clean)), "rows_processed": rows,
        "detection": {p: round(float(np.mean(v)), 4) if v else None for p, v in det.items()},
        "batches_quarantined": f"{quarantined}/{n_batches}",
        "row_detection_in_published_batches": {p: round(float(np.mean(v)), 4) for p, v in det_open.items() if v},
        "clean_batches_with_alert": fa_batches,
        "false_alarm_row_rate_clean": round(fa_rows / max(1, clean_rows), 5),
        "llm_rows_reviewed": llm_rows, "llm_share_of_rows": round(llm_rows / rows, 5),
        "llm_cost_usd": round(llm_cost, 4), "cost_per_m_rows_usd": round(llm_cost / rows * 1e6, 2),
        "local_rows_per_s": round(rows / max(t_local, 1e-9)),
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"pipeline_{mode}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="confirm", choices=list(MODES))
    a = ap.parse_args()
    print(json.dumps(evaluate(mode=a.mode), indent=1))
