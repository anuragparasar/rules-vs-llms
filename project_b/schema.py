"""The data contract for the 311 feed: what a CFO-facing dashboard is allowed to assume.

This is the declarative layer. Every number here is either a published fact (the NYC bounding box,
the Socrata timestamp format) or a contract decision (which columns are mandatory), never a
statistic learned from data.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from .data.fetch import COLUMNS

RAW = Path(__file__).resolve().parent / "data" / "raw"

# Feed types after load: numbers as float, everything else as string (dates stay in the published ISO form).
NUMERIC = {"unique_key": "int", "latitude": "float", "longitude": "float"}
DATE_COLUMNS = ["created_date", "closed_date", "due_date", "resolution_action_updated_date"]
ISO_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}$")
TEXT_COLUMNS = ["resolution_description", "descriptor", "incident_address"]
MANDATORY = ["unique_key", "created_date", "agency", "complaint_type", "status"]
NYC_BBOX = {"lat": (40.49, 40.92), "lon": (-74.27, -73.68)}  # five boroughs, generous margin
BOROUGHS = {"MANHATTAN", "BROOKLYN", "QUEENS", "BRONX", "STATEN ISLAND"}
OPEN_STATUSES = {"Open", "In Progress", "Assigned", "Pending", "Started"}


def typed(df: pd.DataFrame) -> pd.DataFrame:
    """Raw published strings -> feed types (what a downstream loader would hand the checks)."""
    out = df.copy()
    out["unique_key"] = pd.to_numeric(out["unique_key"], errors="coerce").astype("Int64")
    for c in ("latitude", "longitude"):
        out[c] = pd.to_numeric(out[c], errors="coerce").astype("float64")
    for c in out.columns:
        if c not in NUMERIC:
            out[c] = out[c].astype("object")
    return out[COLUMNS]


def load_month(month: int, typed_: bool = True) -> pd.DataFrame:
    df = pd.read_parquet(RAW / f"2023-{month:02d}.parquet")
    return typed(df) if typed_ else df


def parse_ts(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, format="%Y-%m-%dT%H:%M:%S.%f", errors="coerce")
