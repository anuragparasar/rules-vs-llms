"""Reference model fitted on Jan-Feb 2023: the 'known good past' every detector may consult.

Rules use only the frozen lookup tables (ZIP->borough, allowed complaint/descriptor pairs).
Statistical detectors use the distributions (counts, baselines, centroids, vocab).
Evaluation batches come from Apr-Dec, so nothing is tested on the data it was fitted on.
"""
from __future__ import annotations

import pickle
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
import pandas as pd

from .config import DATA
from .schema import BOROUGHS, DATE_COLUMNS, load_month, parse_ts

BATCH = 5000
REF_MONTHS = (1, 2)
TOKEN = re.compile(r"[A-Za-z][A-Za-z'-]+|\d+")


def template(s: pd.Series) -> pd.Series:
    """Resolution text with digits masked: 522 templates cover ~240k January rows."""
    return s.fillna("").str.replace(r"\d", "#", regex=True).str.strip()


def signature(s: pd.Series) -> pd.Series:
    """Shape of a string: digits->9, letters->a. '2023-01-05T10:00:00.000' -> '9999-99-99a99:99:99.999'."""
    return s.fillna("<null>").str.replace(r"\d", "9", regex=True).str.replace(r"[A-Za-z]", "a", regex=True)


def batches(df: pd.DataFrame, size: int = BATCH) -> list[pd.DataFrame]:
    df = df.sort_values("created_date", kind="stable").reset_index(drop=True)
    return [df.iloc[i:i + size].reset_index(drop=True) for i in range(0, len(df) - size + 1, size)]


def column_fingerprint(s: pd.Series) -> dict:
    nn = s.dropna()
    as_str = nn.astype(str)
    return {
        "null": float(s.isna().mean()),
        "numeric": float(pd.to_numeric(as_str, errors="coerce").notna().mean()) if len(nn) else 0.0,
        "len": float(as_str.str.len().mean()) if len(nn) else 0.0,
        "top": set(as_str.value_counts().head(200).index),
        "sig": signature(as_str.head(2000)).value_counts(normalize=True).head(5).to_dict(),
    }


@dataclass
class Reference:
    columns: list[str]
    dtypes: dict
    fingerprints: dict
    date_sig: dict
    zip_boro: dict
    zip_major: dict
    zip_centroid: dict
    pair_counts: Counter
    ct_counts: Counter
    tmpl_status: dict
    tmpl_counts: Counter
    vocab: Counter
    null_base: dict  # (agency, column) -> (mean, std) over reference batches
    dup_rate: tuple
    neardup_rate: tuple
    duration_q: dict
    allowed_pairs: set = field(default_factory=set)


def fit(months=REF_MONTHS) -> Reference:
    df = pd.concat([load_month(m) for m in months], ignore_index=True)
    cols = list(df.columns)
    fps = {c: column_fingerprint(df[c]) for c in cols}
    date_sig = {c: signature(df[c].dropna().head(50000)).value_counts(normalize=True).to_dict() for c in DATE_COLUMNS}

    ok = df["incident_zip"].str.fullmatch(r"\d{5}", na=False) & df["borough"].isin(BOROUGHS)
    zb = df.loc[ok].groupby(["incident_zip", "borough"]).size()
    zip_boro = defaultdict(dict)
    for (z, b), n in zb.items():
        zip_boro[z][b] = int(n)
    zip_major = {z: max(c, key=c.get) for z, c in zip_boro.items() if sum(c.values()) >= 20}

    geo = df.loc[df["latitude"].notna() & df["incident_zip"].notna(), ["incident_zip", "latitude", "longitude"]]
    zip_centroid = {}
    for z, g in geo.groupby("incident_zip"):
        if len(g) >= 20:
            la, lo = g["latitude"].median(), g["longitude"].median()
            d = _km(g["latitude"].to_numpy(), g["longitude"].to_numpy(), la, lo)
            zip_centroid[z] = (float(la), float(lo), float(np.quantile(d, 0.995)))

    pair_counts = Counter(df.groupby(["complaint_type", "descriptor"]).size().to_dict())
    ct_counts = Counter(df["complaint_type"].value_counts().to_dict())
    t = template(df["resolution_description"])
    ts = pd.crosstab(t, df["status"])
    tmpl_status = {k: row[row > 0].to_dict() for k, row in ts.iterrows()}
    tmpl_counts = Counter(t.value_counts().to_dict())
    vocab = Counter()
    for txt in df["resolution_description"].dropna().unique():
        vocab.update(TOKEN.findall(txt))
    for txt in df["descriptor"].dropna().unique():
        vocab.update(TOKEN.findall(txt))

    bs = batches(df)
    null_rows = []
    dup, ndup = [], []
    from .detectors.common import neardup_pairs  # local import: detectors depend on reference

    for b in bs:
        nr = b.drop(columns=["agency"]).isna().groupby(b["agency"]).mean()
        nr["_n"] = b.groupby("agency").size()
        null_rows.append(nr)
        dup.append(b.drop(columns=["unique_key"]).duplicated().mean())
        p = neardup_pairs(b)
        ndup.append((p["same_fields"] >= 0.9).sum() / len(b) if len(p) else 0.0)  # strict pairs only
    allnr = pd.concat(null_rows)
    allnr = allnr[allnr["_n"] >= 30].drop(columns="_n")
    g = allnr.groupby(level=0)
    null_base = {}
    for a, sub in g:
        for c in sub.columns:
            null_base[(a, c)] = (float(sub[c].mean()), float(sub[c].std(ddof=0)) if len(sub) > 1 else 0.0)

    cr, cl = parse_ts(df["created_date"]), parse_ts(df["closed_date"])
    dur = (cl - cr).dt.total_seconds().dropna()
    ref = Reference(
        columns=cols, dtypes={c: str(df[c].dtype) for c in cols}, fingerprints=fps, date_sig=date_sig,
        zip_boro=dict(zip_boro), zip_major=zip_major, zip_centroid=zip_centroid, pair_counts=pair_counts,
        ct_counts=ct_counts, tmpl_status=tmpl_status, tmpl_counts=tmpl_counts, vocab=vocab, null_base=null_base,
        dup_rate=(float(np.mean(dup)), float(np.std(dup))), neardup_rate=(float(np.mean(ndup)), float(np.std(ndup))),
        duration_q={q: float(dur.quantile(q)) for q in (0.0005, 0.001, 0.01, 0.5, 0.99)},
        allowed_pairs={p for p, n in pair_counts.items() if n >= 3},
    )
    return ref


def _km(lat, lon, lat0, lon0):
    return np.hypot((lat - lat0) * 111.0, (lon - lon0) * 84.2)


PATH = DATA / "reference.pkl"


@lru_cache(maxsize=1)
def load() -> Reference:
    if not PATH.exists():
        ref = fit()
        PATH.write_bytes(pickle.dumps(ref))
        return ref
    return pickle.loads(PATH.read_bytes())
