"""Task 2: inject each of the 12 problem types into a clean batch at a controlled rate.

    corrupted, truth = inject(batch, "h", rate=0.02, seed=7)

`truth.rows` are index labels (after injection) of the rows that carry the problem; `truth.batch` says
whether the batch as a whole is corrupted. Batch-level problems (a, b, c, g) also list affected rows where
that is meaningful (rows after a date-format switch, the nulled agency rows).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .reference import Reference, template
from .schema import BOROUGHS

FIRST = ["Maria", "James", "Priya", "Wei", "Fatima", "Carlos", "Olga", "Kwame", "Aisha", "Daniel", "Yuki", "Rahul",
         "Sofia", "Michael", "Leila", "Dmitri", "Grace", "Tomas", "Nia", "Hassan"]
LAST = ["Gonzalez", "Smith", "Patel", "Chen", "Okafor", "Rossi", "Kowalski", "Nguyen", "Haddad", "Johnson",
        "Tanaka", "Mehta", "Ivanova", "Brown", "Rahman", "Silva", "O'Brien", "Kim", "Abebe", "Levy"]
RENAMES = {"incident_zip": ["zip_code", "IncidentZip", "incident_zipcode"], "borough": ["Borough", "boro"],
           "complaint_type": ["complaint", "ComplaintType"], "created_date": ["created", "createdDate"],
           "status": ["state", "Status"], "latitude": ["lat"], "agency": ["agency_code"]}


@dataclass
class Truth:
    problem: str
    batch: bool
    rows: set = field(default_factory=set)
    detail: dict = field(default_factory=dict)


def pick(rng, seq):
    "rng.choice that returns plain Python values (numpy str_ breaks strftime/rename)."
    seq = list(seq)
    return seq[int(rng.integers(len(seq)))]


def _pick(rng, idx, rate, minimum=1):
    idx = np.asarray(idx)
    n = min(len(idx), max(minimum, int(round(rate * len(idx)))))
    return rng.choice(idx, size=n, replace=False) if n else np.array([], dtype=int)


def _insert(df: pd.DataFrame, new_rows: pd.DataFrame, rng) -> tuple[pd.DataFrame, set, list]:
    """Insert copies at random positions. Returns the new frame, the labels of inserted rows, and
    (original_label, copy_label) pairs: either member being flagged counts as detecting the pair."""
    df = df.copy()
    df["_src"] = np.arange(len(df))
    new_rows = new_rows.copy()
    new_rows["_src"] = -1 - np.searchsorted(df.index.to_numpy(), new_rows.index.to_numpy())  # -(1+orig position)
    pos = rng.integers(0, len(df), size=len(new_rows))
    order = np.concatenate([np.arange(len(df)), pos + 0.5 + rng.random(len(pos)) * 0.4])
    out = pd.concat([df, new_rows], ignore_index=True).iloc[np.argsort(order, kind="stable")].reset_index(drop=True)
    label_of_orig = {int(s): i for i, s in zip(out.index, out["_src"]) if s >= 0}
    pairs = [(label_of_orig[int(-1 - s)], i) for i, s in zip(out.index, out["_src"]) if s < 0]
    return out.drop(columns="_src"), {c for _, c in pairs}, pairs


def inject(batch: pd.DataFrame, problem: str, ref: Reference, rate: float = 0.02, seed: int = 0) -> tuple[pd.DataFrame, Truth]:
    rng = np.random.default_rng(seed)
    b = batch.copy()
    n = len(b)

    if problem == "a":  # rename or drop one contract column
        c = pick(rng, sorted(RENAMES))
        if rng.random() < 0.5:
            new = pick(rng, RENAMES[c])
            b = b.rename(columns={c: new})
            return b, Truth("a", True, detail={"renamed": c, "to": new})
        return b.drop(columns=[c]), Truth("a", True, detail={"dropped": c})

    if problem == "b":  # numbers arriving as strings
        c = pick(rng, ["latitude", "longitude", "unique_key"])
        fmt = pick(rng, ["plain", "padded", "comma"]) if c != "unique_key" else "plain"
        v = b[c]
        s = v.map(lambda x: None if pd.isna(x) else (f" {x} " if fmt == "padded" else (f"{x}".replace(".", ",") if fmt == "comma" else f"{x}")))
        b[c] = s.astype(object)
        return b, Truth("b", True, rows=set(b.index[v.notna()]), detail={"column": c, "format": fmt})

    if problem == "c":  # switch created/closed date format from a random row onward
        start = int(rng.integers(int(0.2 * n), int(0.8 * n)))
        fmt = pick(rng, ["%m/%d/%Y %I:%M:%S %p", "%d-%m-%Y %H:%M", "%Y/%m/%d %H:%M:%S"])
        for c in ("created_date", "closed_date"):
            ts = pd.to_datetime(b.loc[start:, c], format="%Y-%m-%dT%H:%M:%S.%f", errors="coerce")
            b.loc[start:, c] = ts.dt.strftime(fmt).where(ts.notna(), None)
        return b, Truth("c", True, rows=set(range(start, n)), detail={"from_row": start, "format": fmt})

    if problem == "d":
        ok = b.index[b["latitude"].notna() & b["longitude"].notna()]
        rows = _pick(rng, ok, rate)
        b.loc[rows, ["latitude", "longitude"]] = b.loc[rows, ["longitude", "latitude"]].to_numpy()
        return b, Truth("d", False, rows=set(rows))

    if problem == "e":
        src = _pick(rng, b.index, rate)
        out, rows, pairs = _insert(b, b.loc[src], rng)
        return out, Truth("e", False, rows=rows, detail={"pairs": pairs})

    if problem == "f":
        src = _pick(rng, b.index[b["incident_address"].notna()], rate)
        cp = b.loc[src].copy()
        ts = pd.to_datetime(cp["created_date"], format="%Y-%m-%dT%H:%M:%S.%f")
        cp["created_date"] = (ts + pd.to_timedelta(rng.integers(1, 180, len(cp)), unit="s")).dt.strftime("%Y-%m-%dT%H:%M:%S.000")
        cp["unique_key"] = pd.array(np.asarray(b["unique_key"].max()) + 1 + np.arange(len(cp)), dtype="Int64")
        tweak = rng.random(len(cp)) < 0.5
        cp.loc[cp.index[tweak], "incident_address"] = cp.loc[cp.index[tweak], "incident_address"].str.title().str.replace(" ", "  ", n=1)
        out, rows, pairs = _insert(b, cp, rng)
        return out, Truth("f", False, rows=rows, detail={"pairs": pairs})

    if problem == "g":  # null spike in one agency
        counts = b["agency"].value_counts()
        agency = pick(rng, counts[counts >= 100].index)
        c = pick(rng, ["incident_zip", "descriptor", "resolution_description", "borough", "latitude"])
        rows_a = b.index[b["agency"] == agency]
        rows = _pick(rng, rows_a, 0.7)
        b.loc[rows, c] = np.nan if c == "latitude" else None
        if c == "latitude":
            b.loc[rows, "longitude"] = np.nan
        return b, Truth("g", True, rows=set(rows), detail={"agency": agency, "column": c})

    if problem == "h":
        ok = b.index[b["closed_date"].notna()]
        rows = _pick(rng, ok, rate)
        cr = pd.to_datetime(b.loc[rows, "created_date"], format="%Y-%m-%dT%H:%M:%S.%f")
        back = pd.to_timedelta(rng.integers(3600, 30 * 86400, len(rows)), unit="s")
        b.loc[rows, "closed_date"] = (cr - back).dt.strftime("%Y-%m-%dT%H:%M:%S.000")
        return b, Truth("h", False, rows=set(rows))

    if problem == "i":
        by_boro = {}
        for z, maj in ref.zip_major.items():
            by_boro.setdefault(maj, []).append(z)
        ok = b.index[b["borough"].isin(BOROUGHS) & b["incident_zip"].isin(ref.zip_major.keys())]
        rows = _pick(rng, ok, rate)
        for r in rows:
            others = [x for x in by_boro if x != b.at[r, "borough"]]
            b.at[r, "incident_zip"] = pick(rng, by_boro[pick(rng, others)])
        return b, Truth("i", False, rows=set(rows))

    if problem == "j":
        by_ct = {}
        for (ct, d), cnt in ref.pair_counts.items():
            if cnt >= 20:
                by_ct.setdefault(ct, set()).add(d)
        ok = b.index[b["complaint_type"].isin(by_ct)]
        rows = _pick(rng, ok, rate)
        all_desc = sorted({d for ds in by_ct.values() for d in ds})
        for r in rows:
            own = {d for (ct, d) in ref.pair_counts if ct == b.at[r, "complaint_type"]}
            while True:
                d = pick(rng, all_desc)
                if d not in own:
                    break
            b.at[r, "descriptor"] = d
        return b, Truth("j", False, rows=set(rows))

    if problem == "k":
        stats = {t: s for t, s in ref.tmpl_status.items() if sum(s.values()) >= 20 and t}
        closed_t = [t for t, s in stats.items() if s.get("Closed", 0) / sum(s.values()) >= 0.99]
        open_t = [t for t, s in stats.items() if s.get("Closed", 0) / sum(s.values()) <= 0.02]
        t_now = template(b["resolution_description"])
        closed_rows = b.index[(b["status"] == "Closed") & t_now.isin(closed_t)]
        rows = _pick(rng, closed_rows, rate)
        for i, r in enumerate(rows):
            if i % 2 == 0 or not open_t:  # status says open, text says done
                b.at[r, "status"] = pick(rng, ["Open", "In Progress", "Assigned"])
            else:  # status says closed, text says still being worked
                b.at[r, "resolution_description"] = pick(rng, open_t).replace("#", "1")
        return b, Truth("k", False, rows=set(rows))

    if problem == "l":
        ok = b.index[b["resolution_description"].notna()]
        rows = _pick(rng, ok, rate)
        for i, r in enumerate(rows):
            name = f"{pick(rng, FIRST)} {pick(rng, LAST)}"
            phone = f"({rng.integers(200, 999)}) 555-{rng.integers(1000, 9999)}"
            email = f"{name.split()[0].lower()}.{name.split()[1].lower().replace(chr(39), '')}{rng.integers(1, 99)}@gmail.com"
            kind = i % 3
            pii = {0: f" Caller {name} can be reached at {phone}.",
                   1: f" Please email the complainant at {email}.",
                   2: f" Complainant {name} was not home."}[kind]
            b.at[r, "resolution_description"] = str(b.at[r, "resolution_description"]) + pii
        return b, Truth("l", False, rows=set(rows))

    raise ValueError(problem)
