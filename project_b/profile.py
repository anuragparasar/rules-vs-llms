"""Task 1: profile the raw 2023 data. Streams month by month (the full year does not fit in RAM here).

Every finding has a count, a denominator and up to 3 real examples (unique_key + the offending values).

    python -m project_b.profile
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from .config import RESULTS
from .data.fetch import COLUMNS
from .schema import BOROUGHS, NYC_BBOX, load_month, parse_ts

PHONE = re.compile(r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
PLACEHOLDERS = {"Unspecified", "UNSPECIFIED", "N/A", "NA", "UNKNOWN", "Unknown", "0", "00000", "None"}


class Finding:
    def __init__(self, key, title, columns):
        self.key, self.title, self.columns = key, title, columns
        self.count, self.examples = 0, []

    def add(self, mask: pd.Series, df: pd.DataFrame):
        n = int(mask.sum())
        self.count += n
        if n and len(self.examples) < 3:
            for _, r in df.loc[mask, ["unique_key", *self.columns]].head(3 - len(self.examples)).iterrows():
                self.examples.append({k: (None if pd.isna(v) else str(v)[:160]) for k, v in r.items()})


def run() -> dict:
    F = {}

    def f(key, title, cols):
        F[key] = Finding(key, title, cols)
        return F[key]

    checks = [
        f("closed_before_created", "closed_date earlier than created_date", ["created_date", "closed_date"]),
        f("closed_equals_created", "closed_date exactly equal to created_date (instant closure)", ["agency", "created_date", "closed_date"]),
        f("created_midnight", "created_date at exactly 00:00:00.000 (time component missing)", ["agency", "created_date"]),
        f("closed_far_future", "closed_date after 2026-12-31", ["created_date", "closed_date"]),
        f("closed_status_no_date", "status 'Closed' but closed_date null", ["status", "closed_date"]),
        f("open_status_with_date", "status not 'Closed' but closed_date present", ["status", "closed_date"]),
        f("due_before_created", "due_date earlier than created_date", ["created_date", "due_date"]),
        f("resolution_update_before_created", "resolution_action_updated_date earlier than created_date", ["created_date", "resolution_action_updated_date"]),
        f("latlon_missing", "latitude/longitude null", ["agency", "incident_address", "latitude"]),
        f("latlon_outside_nyc", "lat/lon present but outside the NYC bounding box", ["latitude", "longitude", "incident_zip"]),
        f("latlon_swapped_like", "latitude looks like a longitude (swapped)", ["latitude", "longitude"]),
        f("zip_missing", "incident_zip null", ["agency", "complaint_type", "incident_address"]),
        f("zip_bad_format", "incident_zip not a 5-digit code", ["incident_zip", "borough"]),
        f("borough_unspecified", "borough not one of the five boroughs", ["borough", "incident_zip"]),
        f("descriptor_missing", "descriptor null while complaint_type present", ["complaint_type", "descriptor"]),
        f("closed_no_resolution", "status 'Closed' with no resolution_description", ["agency", "status"]),
        f("phone_in_resolution", "phone-number pattern inside resolution_description", ["resolution_description"]),
        f("email_in_resolution", "email pattern inside resolution_description", ["resolution_description"]),
    ]
    _ = checks
    rows = 0
    nulls, placeholders = Counter(), Counter()
    zip_boro, pair_counts, status_counts = defaultdict(Counter), Counter(), Counter()
    agency_names, ct_raw = defaultdict(set), defaultdict(set)
    key_hashes, row_hashes = [], []
    lat_lo, lat_hi = NYC_BBOX["lat"]
    lon_lo, lon_hi = NYC_BBOX["lon"]

    for m in range(1, 13):
        df = load_month(m)
        rows += len(df)
        for c in COLUMNS:
            nulls[c] += int(df[c].isna().sum())
            if df[c].dtype == object:
                placeholders[c] += int(df[c].isin(PLACEHOLDERS).sum())
        cr, cl = parse_ts(df["created_date"]), parse_ts(df["closed_date"])
        du, ru = parse_ts(df["due_date"]), parse_ts(df["resolution_action_updated_date"])
        closed = df["status"].eq("Closed")
        F["closed_before_created"].add(cl < cr, df)
        F["closed_equals_created"].add(cl == cr, df)
        F["created_midnight"].add(df["created_date"].str.endswith("T00:00:00.000", na=False), df)
        F["closed_far_future"].add(cl > pd.Timestamp("2026-12-31"), df)
        F["closed_status_no_date"].add(closed & cl.isna(), df)
        F["open_status_with_date"].add(~closed & cl.notna(), df)
        F["due_before_created"].add(du < cr, df)
        F["resolution_update_before_created"].add(ru < cr, df)
        lat, lon = df["latitude"], df["longitude"]
        F["latlon_missing"].add(lat.isna() | lon.isna(), df)
        inside = lat.between(lat_lo, lat_hi) & lon.between(lon_lo, lon_hi)
        F["latlon_outside_nyc"].add(lat.notna() & lon.notna() & ~inside, df)
        F["latlon_swapped_like"].add(lat.between(lon_lo, lon_hi) & lon.between(lat_lo, lat_hi), df)
        z = df["incident_zip"]
        F["zip_missing"].add(z.isna(), df)
        F["zip_bad_format"].add(z.notna() & ~z.str.fullmatch(r"\d{5}", na=False), df)
        F["borough_unspecified"].add(~df["borough"].isin(BOROUGHS), df)
        F["descriptor_missing"].add(df["complaint_type"].notna() & df["descriptor"].isna(), df)
        F["closed_no_resolution"].add(closed & df["resolution_description"].isna(), df)
        res = df["resolution_description"].fillna("")
        F["phone_in_resolution"].add(res.str.contains(PHONE), df)
        F["email_in_resolution"].add(res.str.contains(EMAIL), df)

        ok = z.str.fullmatch(r"\d{5}", na=False) & df["borough"].isin(BOROUGHS)
        for (zz, b), n in df.loc[ok].groupby(["incident_zip", "borough"]).size().items():
            zip_boro[zz][b] += int(n)
        pair_counts.update(df.groupby(["complaint_type", "descriptor"], dropna=False).size().to_dict())
        status_counts.update(df["status"].value_counts(dropna=False).to_dict())
        for a, names in df.groupby("agency")["agency_name"].unique().items():
            agency_names[a] |= set(map(str, names))
        for ct in df["complaint_type"].dropna().unique():
            ct_raw[ct.strip().lower()].add(ct)
        key_hashes.append(df["unique_key"].to_numpy(dtype="float64"))
        row_hashes.append(pd.util.hash_pandas_object(df.drop(columns=["unique_key"]), index=False).to_numpy())
        print(f"profiled 2023-{m:02d}: {len(df):,} rows", flush=True)
        del df

    keys = np.concatenate(key_hashes)
    hashes = np.concatenate(row_hashes)
    dup_keys = int(pd.Series(keys).duplicated().sum())
    same_content = int(pd.Series(hashes).duplicated().sum())

    # ZIP -> borough: rows whose borough disagrees with the ZIP's dominant borough (ZIPs with >= 50 rows, >= 90% dominant)
    zip_incons, zip_examples = 0, []
    for zz, c in zip_boro.items():
        tot = sum(c.values())
        b, top = c.most_common(1)[0]
        if tot >= 50 and top / tot >= 0.9 and tot > top:
            zip_incons += tot - top
            if len(zip_examples) < 3:
                zip_examples.append({"incident_zip": zz, "dominant": b, "others": dict(c.most_common()[1:3])})
    rare_pairs = sum(1 for (ct, d), n in pair_counts.items() if n == 1 and isinstance(d, str))
    ct_variants = {k: sorted(v) for k, v in ct_raw.items() if len(v) > 1}
    multi_name = {a: sorted(n)[:4] for a, n in agency_names.items() if len(n) > 1}

    out = {
        "rows": rows,
        "findings": [{"key": x.key, "title": x.title, "count": x.count, "pct": round(100 * x.count / rows, 3),
                      "examples": x.examples} for x in F.values()],
        "duplicate_unique_keys": dup_keys,
        "rows_identical_except_unique_key": same_content,
        "zip_borough_inconsistent_rows": zip_incons, "zip_borough_examples": zip_examples,
        "complaint_descriptor_pairs_seen_once": rare_pairs,
        "complaint_type_case_or_space_variants": ct_variants,
        "agency_codes_with_multiple_names": multi_name,
        "status_distribution": {str(k): int(v) for k, v in status_counts.most_common()},
        "null_pct": {c: round(100 * nulls[c] / rows, 2) for c in COLUMNS},
        "placeholder_pct": {c: round(100 * placeholders[c] / rows, 2) for c in COLUMNS if placeholders[c]},
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "profile.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    r = run()
    for fd in r["findings"]:
        print(f"{fd['count']:>9,} ({fd['pct']:>6}%)  {fd['title']}")
    for k in ("duplicate_unique_keys", "rows_identical_except_unique_key", "zip_borough_inconsistent_rows",
              "complaint_descriptor_pairs_seen_once"):
        print(k, r[k])
    print("status", r["status_distribution"])
