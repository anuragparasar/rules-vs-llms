"""Family (a): declarative rules and schema checks. Only the contract (schema.py) and frozen lookup tables."""
from __future__ import annotations

import re

import pandas as pd

from ..reference import Reference
from ..schema import BOROUGHS, ISO_TS, MANDATORY, NUMERIC, NYC_BBOX, OPEN_STATUSES, parse_ts
from .common import Alert, col, neardup_pairs

F = "rule"
PHONE = re.compile(r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
NAME_CUE = re.compile(r"\b(?i:caller|complainant|contact|mr\.?|mrs\.?|ms\.?)\s+[A-Z][a-z]+\s+[A-Z][a-z'-]+")
CLOSED_WORDS = re.compile(r"\b(?:closed|resolved|completed|no further action|took action to fix|was fixed|issued a summons|no violations? (?:were|was) issued|determined that)", re.I)
OPEN_WORDS = re.compile(r"\b(?:will (?:be|review|inspect)|is being|has been assigned|in progress|pending|scheduled|has not yet|still open)\b", re.I)


def a(b: pd.DataFrame, ref: Reference):
    missing = [c for c in ref.columns if c not in b.columns]
    extra = [c for c in b.columns if c not in ref.columns]
    if missing or extra:
        return [Alert("a", F, f"Schema mismatch: missing {missing}, unexpected {extra}", column=",".join(missing + extra),
                      evidence={"missing": missing, "unexpected": extra})]
    return []


def b_(b: pd.DataFrame, ref: Reference):
    out = []
    for c, kind in NUMERIC.items():
        if c in b.columns and not pd.api.types.is_numeric_dtype(b[c]):
            out.append(Alert("b", F, f"Column {c} should be {kind} but arrived as {b[c].dtype}", column=c,
                             evidence={"expected": kind, "observed": str(b[c].dtype), "sample": b[c].dropna().astype(str).head(3).tolist()}))
    return out


def c(b: pd.DataFrame, ref: Reference):
    out = []
    for cname in ("created_date", "closed_date"):
        s = col(b, cname)
        if s is None:
            continue
        bad = s.notna() & ~s.astype(str).str.match(ISO_TS)
        if bad.any():
            rows = list(b.index[bad])
            out.append(Alert("c", F, f"{len(rows)} values in {cname} are not ISO 'YYYY-MM-DDThh:mm:ss.fff' (first at row {rows[0]})",
                             rows=rows, column=cname, evidence={"example": str(s[bad].iloc[0]), "expected": "2023-01-05T10:00:00.000"}))
    return out


def d(b: pd.DataFrame, ref: Reference):
    lat, lon = col(b, "latitude"), col(b, "longitude")
    if lat is None or lon is None or not (pd.api.types.is_numeric_dtype(lat) and pd.api.types.is_numeric_dtype(lon)):
        return []  # a type change is reported by check (b); don't crash here
    (la0, la1), (lo0, lo1) = NYC_BBOX["lat"], NYC_BBOX["lon"]
    swapped = lat.between(lo0, lo1) & lon.between(la0, la1)
    if not swapped.any():
        return []
    rows = list(b.index[swapped])
    return [Alert("d", F, f"{len(rows)} rows have latitude in the longitude range and vice versa (NYC bbox)", rows=rows,
                  column="latitude,longitude", evidence={"bbox": NYC_BBOX, "example": [float(lat[swapped].iloc[0]), float(lon[swapped].iloc[0])]})]


def e(b: pd.DataFrame, ref: Reference):
    dup = b.drop(columns=[x for x in ("unique_key",) if x in b.columns]).astype(str).duplicated()
    key_dup = b["unique_key"].duplicated() if "unique_key" in b.columns else dup & False
    m = dup | key_dup
    if not m.any():
        return []
    rows = list(b.index[m])
    return [Alert("e", F, f"{len(rows)} rows are exact copies of an earlier row (all fields, or the same unique_key)", rows=rows,
                  evidence={"first_copy_row": rows[0]})]


def f(b: pd.DataFrame, ref: Reference):
    p = neardup_pairs(b, window_s=300)
    if p.empty:
        return []
    p = p[p["same_fields"] >= 0.999]  # rule: every compared field identical, created within 5 minutes
    if p.empty:
        return []
    rows = sorted(set(p["j"]))
    return [Alert("f", F, f"{len(rows)} rows repeat an earlier request at the same address with every other field identical within 5 min",
                  rows=rows, evidence={"pairs": p[["i", "j", "dt"]].head(3).to_dict("records")})]


def g(b: pd.DataFrame, ref: Reference):
    out = []
    if "agency" not in b.columns:
        return out
    for cname in [x for x in b.columns if x != "agency"]:  # contract: no column may be >50% null for one agency
        rates = b[cname].isna().groupby(b["agency"]).agg(["mean", "size"])
        for agency, r in rates[(rates["size"] >= 30) & (rates["mean"] > 0.5)].iterrows():
            rows = list(b.index[(b["agency"] == agency) & b[cname].isna()])
            out.append(Alert("g", F, f"{agency}: {cname} is null in {r['mean']:.0%} of {int(r['size'])} rows (contract: <= 50%)",
                             rows=rows, column=cname, evidence={"agency": agency, "null_rate": round(r["mean"], 3), "threshold": 0.5}))
    return out


def h(b: pd.DataFrame, ref: Reference):
    cr, cl = col(b, "created_date"), col(b, "closed_date")
    if cr is None or cl is None:
        return []
    bad = parse_ts(cl.astype(str)) < parse_ts(cr.astype(str))
    if not bad.any():
        return []
    rows = list(b.index[bad])
    r0 = rows[0]
    return [Alert("h", F, f"{len(rows)} rows closed before they were created", rows=rows, column="closed_date",
                  evidence={"row": r0, "created": str(cr[r0]), "closed": str(cl[r0])})]


def i(b: pd.DataFrame, ref: Reference):
    z, boro = col(b, "incident_zip"), col(b, "borough")
    if z is None or boro is None:
        return []
    expected = z.map(ref.zip_major)
    bad = expected.notna() & boro.isin(BOROUGHS) & (expected != boro)
    if not bad.any():
        return []
    rows = list(b.index[bad])
    r0 = rows[0]
    return [Alert("i", F, f"{len(rows)} rows have a ZIP that belongs to a different borough (ZIP lookup table)", rows=rows,
                  column="incident_zip", evidence={"row": r0, "zip": z[r0], "borough": boro[r0], "zip_table_says": expected[r0]})]


def j(b: pd.DataFrame, ref: Reference):
    ct, ds = col(b, "complaint_type"), col(b, "descriptor")
    if ct is None or ds is None:
        return []
    pairs = list(zip(ct, ds))
    bad = pd.Series([(p not in ref.allowed_pairs) and isinstance(p[1], str) for p in pairs], index=b.index)
    if not bad.any():
        return []
    rows = list(b.index[bad])
    r0 = rows[0]
    return [Alert("j", F, f"{len(rows)} rows use a descriptor not in the allowed list for their complaint type", rows=rows,
                  column="descriptor", evidence={"row": r0, "complaint_type": ct[r0], "descriptor": ds[r0]})]


def k(b: pd.DataFrame, ref: Reference):
    st, res = col(b, "status"), col(b, "resolution_description")
    if st is None or res is None:
        return []
    txt = res.fillna("")
    bad = (st.isin(OPEN_STATUSES) & txt.str.contains(CLOSED_WORDS)) | (st.eq("Closed") & txt.str.contains(OPEN_WORDS))
    if not bad.any():
        return []
    rows = list(b.index[bad])
    r0 = rows[0]
    return [Alert("k", F, f"{len(rows)} rows: status contradicts resolution keywords", rows=rows, column="status",
                  evidence={"row": r0, "status": st[r0], "resolution": str(res[r0])[:140]})]


def l(b: pd.DataFrame, ref: Reference):
    out = []
    for cname in ("resolution_description", "descriptor"):
        s = col(b, cname)
        if s is None:
            continue
        txt = s.fillna("").astype(str)
        hit = txt.str.contains(PHONE) | txt.str.contains(EMAIL) | txt.str.contains(NAME_CUE)
        if hit.any():
            rows = list(b.index[hit])
            out.append(Alert("l", F, f"{len(rows)} {cname} values contain a phone, email or 'Caller <Name>' pattern", rows=rows,
                             column=cname, evidence={"row": rows[0], "text": txt[rows[0]][:160]}))
    return out


DETECTORS = {"a": a, "b": b_, "c": c, "d": d, "e": e, "f": f, "g": g, "h": h, "i": i, "j": j, "k": k, "l": l}
