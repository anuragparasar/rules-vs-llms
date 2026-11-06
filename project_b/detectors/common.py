"""Shared detector types and helpers."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

PROBLEMS = {
    "a": "Renamed or dropped column",
    "b": "Column type change (numbers arriving as strings)",
    "c": "Date format switch partway through a batch",
    "d": "Latitude and longitude swapped",
    "e": "Exact duplicates",
    "f": "Near-duplicates (same request, slightly altered timestamp or text)",
    "g": "Null spike in one agency's records",
    "h": "Closed date earlier than created date",
    "i": "ZIP code inconsistent with borough",
    "j": "Complaint Type inconsistent with Descriptor",
    "k": "Resolution Description contradicting Status",
    "l": "Personal data inside free-text fields",
}
BATCH_LEVEL = {"a", "b", "c", "g"}  # judged per batch; the rest per row


@dataclass
class Alert:
    problem: str
    family: str  # rule | stat | llm
    message: str
    rows: list = field(default_factory=list)  # index labels in the batch
    column: str | None = None
    evidence: dict = field(default_factory=dict)  # observed vs expected
    deterministic: bool = True

    def explain_score(self) -> int:
        """0-4: names where (column/rows), shows evidence (observed vs expected), reproducible, says why."""
        return (int(bool(self.column or self.rows)) + int(bool(self.evidence)) + int(self.deterministic)
                + int(len(self.message) >= 20))


def col(b: pd.DataFrame, name: str) -> pd.Series | None:
    return b[name] if name in b.columns else None


def norm_text(s: pd.Series) -> pd.Series:
    return s.fillna("").astype(str).str.upper().str.replace(r"\s+", " ", regex=True).str.strip()


def as_str(x):
    """Null-safe string view. pandas 3 `.astype(str)` keeps missing values as NaN and NaN != NaN, which made
    two identical rows with a null field compare unequal (found by the duplicate-pair test)."""
    if isinstance(x, pd.DataFrame):
        return x.astype(object).where(x.notna(), "<NA>").astype(str)
    return x.astype(object).where(x.notna(), "<NA>").astype(str)


def neardup_pairs(b: pd.DataFrame, window_s: int = 600) -> pd.DataFrame:
    """Candidate pairs: same complaint type + normalised address, created within `window_s`, different key,
    not exact content duplicates. Returns one row per pair with comparison features."""
    need = {"complaint_type", "incident_address", "created_date", "unique_key"}
    if not need <= set(b.columns):
        return pd.DataFrame(columns=["i", "j"])
    from ..schema import parse_ts

    d = pd.DataFrame({
        "ct": b["complaint_type"].astype(str), "addr": norm_text(b["incident_address"]),
        "t": parse_ts(b["created_date"].astype(str)), "key": b["unique_key"],
    })
    d = d[(d["addr"] != "") & d["t"].notna()]
    d["i"] = d.index
    m = d.merge(d, on=["ct", "addr"], suffixes=("_1", "_2"))
    m = m[(m["i_1"] < m["i_2"]) & (m["key_1"] != m["key_2"])]
    m["dt"] = (m["t_2"] - m["t_1"]).dt.total_seconds().abs()
    m = m[m["dt"] <= window_s]
    if m.empty:
        return pd.DataFrame(columns=["i", "j", "dt", "same_fields"])
    cmp_cols = [c for c in ("descriptor", "closed_date", "status", "resolution_description", "latitude", "longitude",
                            "location_type", "incident_zip", "agency", "open_data_channel_type") if c in b.columns]
    left, right = b.loc[m["i_1"].to_numpy(), cmp_cols].reset_index(drop=True), b.loc[m["i_2"].to_numpy(), cmp_cols].reset_index(drop=True)
    same = np.zeros(len(m))
    for c in cmp_cols:
        lv, rv = as_str(left[c]).str.upper().str.strip(), as_str(right[c]).str.upper().str.strip()
        same += (lv.to_numpy() == rv.to_numpy())
    out = pd.DataFrame({"i": m["i_1"].to_numpy(), "j": m["i_2"].to_numpy(), "dt": m["dt"].to_numpy(),
                        "same_fields": same / max(1, len(cmp_cols))})
    content = as_str(b.drop(columns=[c for c in ("unique_key",) if c in b.columns]))
    exact = (content.loc[out["i"]].to_numpy() == content.loc[out["j"]].to_numpy()).all(axis=1)
    return out[~exact].reset_index(drop=True)
