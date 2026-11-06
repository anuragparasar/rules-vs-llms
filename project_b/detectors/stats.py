"""Family (b): statistical / ML detectors. Everything is learned from the Jan-Feb reference distributions;
thresholds are probabilities or z-scores, not hand-written domain facts."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..reference import TOKEN, Reference, column_fingerprint, signature, template
from ..schema import BOROUGHS, parse_ts
from .common import Alert, col, neardup_pairs

F = "stat"


def _sim(fa: dict, fb: dict) -> float:
    top = len(fa["top"] & fb["top"]) / max(1, len(fa["top"] | fb["top"]))
    sig = sum(min(fa["sig"].get(k, 0), v) for k, v in fb["sig"].items())
    return float(np.mean([1 - abs(fa["null"] - fb["null"]), 1 - abs(fa["numeric"] - fb["numeric"]),
                          1 - min(1, abs(fa["len"] - fb["len"]) / max(1, fb["len"])), top, sig]))


def a(b: pd.DataFrame, ref: Reference):
    """Match every reference column to the batch column whose *content* looks most like it (names ignored)."""
    fps = {c: column_fingerprint(b[c]) for c in b.columns}
    out = []
    for rc in ref.columns:
        scores = {bc: _sim(fps[bc], ref.fingerprints[rc]) for bc in b.columns}
        best = max(scores, key=scores.get)
        if best != rc and scores[best] > 0.75 and (rc not in scores or scores[best] - scores[rc] > 0.05):
            out.append(Alert("a", F, f"Column '{best}' looks like reference column '{rc}' (content similarity {scores[best]:.2f})",
                             column=best, evidence={"reference": rc, "similarity": round(scores[best], 3),
                                                    "similarity_of_same_name": round(scores.get(rc, 0), 3)}))
        elif rc not in b.columns:
            out.append(Alert("a", F, f"No column resembles reference column '{rc}' (best '{best}' {scores[best]:.2f})",
                             column=rc, evidence={"best": best, "similarity": round(scores[best], 3)}))
    return out


def b_(b: pd.DataFrame, ref: Reference):
    out = []
    for c, dt in ref.dtypes.items():
        if c in b.columns and dt in ("float64", "Int64"):
            types = b[c].dropna().map(lambda x: type(x).__name__).value_counts(normalize=True)
            share = float(types.get("str", 0.0))
            if share > 0.01:
                out.append(Alert("b", F, f"{share:.0%} of {c} values are text; reference column is 100% numeric", column=c,
                                 evidence={"type_mix": types.round(3).to_dict()}))
    return out


def c(b: pd.DataFrame, ref: Reference):
    out = []
    for cname in ("created_date", "closed_date"):
        s = col(b, cname)
        if s is None:
            continue
        sig = signature(s.dropna().astype(str))
        p = sig.map(ref.date_sig.get(cname, {})).fillna(0)
        rare = p < 1e-4
        if rare.mean() > 0.01:
            rows = list(sig.index[rare])
            out.append(Alert("c", F, f"{rare.mean():.0%} of {cname} values have a shape never seen in reference (e.g. '{sig[rare].iloc[0]}'), starting row {rows[0]}",
                             rows=rows, column=cname, evidence={"new_shape": sig[rare].iloc[0], "reference_shape": max(ref.date_sig[cname], key=ref.date_sig[cname].get)}))
    return out


def d(b: pd.DataFrame, ref: Reference):
    lat, lon, z = col(b, "latitude"), col(b, "longitude"), col(b, "incident_zip")
    if lat is None or lon is None or z is None or not (pd.api.types.is_numeric_dtype(lat) and pd.api.types.is_numeric_dtype(lon)):
        return []
    cen = z.map(ref.zip_centroid)
    ok = cen.notna() & lat.notna()
    if not ok.any():
        return []
    c_lat = cen[ok].map(lambda t: t[0]); c_lon = cen[ok].map(lambda t: t[1]); rad = cen[ok].map(lambda t: t[2])
    dist = np.hypot((lat[ok] - c_lat) * 111.0, (lon[ok] - c_lon) * 84.2)
    bad = dist > np.maximum(3 * rad, 5.0)
    if not bad.any():
        return []
    rows = list(bad.index[bad])
    r0 = rows[0]
    return [Alert("d", F, f"{len(rows)} rows are far from their ZIP's usual location (> 3x the ZIP's 99.5% radius)", rows=rows,
                  column="latitude,longitude", evidence={"row": r0, "km_from_zip_centroid": round(float(dist[r0]), 1), "zip_radius_km": round(float(rad[r0]), 2)})]


def e(b: pd.DataFrame, ref: Reference):
    dup = b.drop(columns=[x for x in ("unique_key",) if x in b.columns]).astype(str).duplicated()
    mu, sd = ref.dup_rate
    z = (dup.mean() - mu) / max(sd, 1e-4)
    if z <= 4:
        return []
    rows = list(b.index[dup])
    return [Alert("e", F, f"Duplicate rate {dup.mean():.2%} vs reference {mu:.3%} (z={z:.0f})", rows=rows,
                  evidence={"rate": round(float(dup.mean()), 4), "reference_mean": round(mu, 5), "z": round(float(z), 1)})]


def f(b: pd.DataFrame, ref: Reference):
    """Batch-level anomaly first (is the strict near-duplicate rate unusual?), then attribute to rows."""
    p = neardup_pairs(b)
    if p.empty:
        return []
    hits = p[p["same_fields"] >= 0.9]
    mu, sd = ref.neardup_rate
    rate = len(hits) / len(b)
    z = (rate - mu) / max(sd, 1e-4)
    if z <= 4:
        return []
    rows = sorted(set(hits["j"]))
    return [Alert("f", F, f"Near-duplicate pair rate {rate:.2%} vs reference {mu:.2%} (z={z:.1f}); {len(rows)} rows match an earlier one on >=90% of fields",
                  rows=rows, evidence={"rate": round(rate, 4), "reference_mean": round(mu, 4), "z": round(float(z), 1)})]


def g(b: pd.DataFrame, ref: Reference):
    out = []
    if "agency" not in b.columns:
        return out
    nr = b.drop(columns=["agency"]).isna().groupby(b["agency"]).mean()
    size = b.groupby("agency").size()
    for agency, row in nr.iterrows():
        if size[agency] < 30:
            continue
        for cname, r in row.items():
            mu, sd = ref.null_base.get((agency, cname), (None, None))
            if mu is None:
                continue
            z = (r - mu) / max(sd, 0.02)
            if z > 5 and r - mu > 0.2:
                rows = list(b.index[(b["agency"] == agency) & b[cname].isna()])
                out.append(Alert("g", F, f"{agency}: {cname} null rate {r:.0%} vs usual {mu:.1%} (z={z:.0f})", rows=rows, column=cname,
                                 evidence={"agency": agency, "null_rate": round(float(r), 3), "baseline": round(mu, 4), "z": round(float(z), 1)}))
    return out


def h(b: pd.DataFrame, ref: Reference):
    cr, cl = col(b, "created_date"), col(b, "closed_date")
    if cr is None or cl is None:
        return []
    dur = (parse_ts(cl.astype(str)) - parse_ts(cr.astype(str))).dt.total_seconds()
    lo = ref.duration_q[0.0005]
    bad = dur < lo
    if not bad.any():
        return []
    rows = list(b.index[bad])
    return [Alert("h", F, f"{len(rows)} rows have open-to-close time below the reference 0.05th percentile ({lo:.0f}s)", rows=rows,
                  column="closed_date", evidence={"row": rows[0], "duration_s": float(dur[rows[0]]), "p0.05_s": lo})]


def i(b: pd.DataFrame, ref: Reference):
    z, boro = col(b, "incident_zip"), col(b, "borough")
    if z is None or boro is None:
        return []
    probs = []
    for zz, bb in zip(z, boro):
        cnt = ref.zip_boro.get(zz)
        if not cnt or bb not in BOROUGHS or sum(cnt.values()) < 20:
            probs.append(1.0)
        else:
            probs.append((cnt.get(bb, 0) + 1) / (sum(cnt.values()) + 5))
    p = pd.Series(probs, index=b.index)
    bad = p < 0.02
    if not bad.any():
        return []
    rows = list(b.index[bad])
    r0 = rows[0]
    return [Alert("i", F, f"{len(rows)} rows: P(borough | ZIP) < 2% in reference", rows=rows, column="incident_zip",
                  evidence={"row": r0, "zip": z[r0], "borough": boro[r0], "p": round(float(p[r0]), 4)})]


def j(b: pd.DataFrame, ref: Reference):
    ct, ds = col(b, "complaint_type"), col(b, "descriptor")
    if ct is None or ds is None:
        return []
    p = pd.Series([(ref.pair_counts.get((x, y), 0) + 0.5) / (ref.ct_counts.get(x, 0) + 50) for x, y in zip(ct, ds)], index=b.index)
    bad = (p < 2e-4) & ds.notna() & ct.isin(ref.ct_counts.keys())
    if not bad.any():
        return []
    rows = list(b.index[bad])
    r0 = rows[0]
    return [Alert("j", F, f"{len(rows)} rows: P(descriptor | complaint type) < 0.02% in reference", rows=rows, column="descriptor",
                  evidence={"row": r0, "complaint_type": ct[r0], "descriptor": ds[r0], "p": float(p[r0])})]


def k(b: pd.DataFrame, ref: Reference):
    st, res = col(b, "status"), col(b, "resolution_description")
    if st is None or res is None:
        return []
    t = template(res)
    probs = []
    for tt, ss in zip(t, st):
        dist = ref.tmpl_status.get(tt)
        n = sum(dist.values()) if dist else 0
        probs.append(1.0 if n < 20 else (dist.get(ss, 0) + 0.5) / (n + 3.5))
    p = pd.Series(probs, index=b.index)
    bad = p < 0.01
    if not bad.any():
        return []
    rows = list(b.index[bad])
    r0 = rows[0]
    return [Alert("k", F, f"{len(rows)} rows: this resolution text almost never goes with this status (P < 1%)", rows=rows, column="status",
                  evidence={"row": r0, "status": st[r0], "p": round(float(p[r0]), 4), "resolution": str(res[r0])[:120]})]


def l(b: pd.DataFrame, ref: Reference):
    res = col(b, "resolution_description")
    if res is None:
        return []
    t = template(res)
    unknown = ~t.isin(ref.tmpl_counts.keys()) & res.notna()
    rows, ex = [], None
    for idx in b.index[unknown]:
        txt = str(res[idx])
        toks = TOKEN.findall(txt)
        oov_caps = [w for w in toks if w[0].isupper() and w not in ref.vocab and not w.isupper()]
        long_digits = sum(1 for w in toks if w.isdigit()) >= 3 or "@" in txt
        if len(oov_caps) >= 2 or long_digits:
            rows.append(idx)
            ex = ex or {"row": idx, "unseen_capitalised_tokens": oov_caps[:4], "text": txt[-120:]}
    if not rows:
        return []
    return [Alert("l", F, f"{len(rows)} resolution texts deviate from every known template with unseen proper-noun/number tokens",
                  rows=rows, column="resolution_description", evidence=ex)]


DETECTORS = {"a": a, "b": b_, "c": c, "d": d, "e": e, "f": f, "g": g, "h": h, "i": i, "j": j, "k": k, "l": l}
