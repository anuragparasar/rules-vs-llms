"""Render results/*.json into results/summary_project_b.md (tables pasted into RESULTS_B.md)."""
from __future__ import annotations

import json

from .config import RESULTS
from .detectors.common import PROBLEMS


def _load(name):
    p = RESULTS / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def detector_table(det: dict) -> str:
    by = {(r["family"], r["problem"]): r for r in det["results"]}
    lines = ["| Problem | Family | Detection | False alarms on clean | Alerts on raw data | Rows/s | $ per 1M rows | Explain (0-4) |",
             "|---|---|---|---|---|---|---|---|"]
    for p, name in PROBLEMS.items():
        for fam in ("rule", "stat", "llm"):
            r = by.get((fam, p))
            if not r:
                continue
            fa = r.get("false_alarm_row_rate")
            fa_s = f"{r['false_alarm_batches']} batches" if p in "abcg" else (f"{100 * fa:.3f}% rows" if fa is not None else "-")
            raw = r.get("raw_alert_row_rate")
            raw_s = (f"{r['raw_alert_batches']} batches" if p in "abcg" else f"{100 * raw:.3f}% rows") if raw is not None else "-"
            lines.append(f"| {p}. {name} | {fam} | {100 * r['detection']:.1f}% | {fa_s} | {raw_s} | {r['rows_per_s']:,} | "
                         f"{r['cost_per_m_rows_usd']:.2f} | {r.get('explain') if r.get('explain') is not None else '-'} |")
    return "\n".join(lines)


def write() -> str:
    det, prof = _load("detectors.json"), _load("profile.json")
    parts = ["# Project B: reproduced numbers", ""]
    if prof:
        parts += [f"## Raw 2023 profile ({prof['rows']:,} rows)", "", "| Finding | Rows | % |", "|---|---|---|"]
        parts += [f"| {f['title']} | {f['count']:,} | {f['pct']} |" for f in prof["findings"] if f["count"]]
        parts += [f"| rows identical to another except unique_key | {prof['rows_identical_except_unique_key']:,} | |",
                  f"| rows whose borough disagrees with their ZIP's dominant borough | {prof['zip_borough_inconsistent_rows']:,} | |", ""]
    if det:
        parts += ["## Detectors (Task 4)", "", detector_table(det), ""]
    for mode in ("off", "confirm", "confirm_all"):
        pl = _load(f"pipeline_{mode}.json")
        if pl:
            parts += [f"## Hybrid pipeline, LLM mode = {mode}", "", "```", json.dumps({k: v for k, v in pl.items() if k != "plan"}, indent=1), "```", ""]
    out = "\n".join(parts)
    (RESULTS / "summary_project_b.md").write_text(out, encoding="utf-8")
    return out

