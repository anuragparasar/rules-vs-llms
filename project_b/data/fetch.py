"""Download NYC 311 Service Requests created in calendar year 2023 (NYC Open Data, dataset erm2-nwe9).

Pulls one month at a time from the SODA 2.1 CSV endpoint, keeps every value as the raw published
string (profiling must see the data exactly as published), and writes data/raw/2023-MM.parquet.
Idempotent: months already on disk are skipped.

    python -m project_b.data.fetch
"""
from __future__ import annotations

import io
import time
from pathlib import Path

import pandas as pd
import requests

URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
RAW = Path(__file__).resolve().parent / "raw"
COLUMNS = [
    "unique_key", "created_date", "closed_date", "agency", "agency_name", "complaint_type", "descriptor",
    "location_type", "incident_zip", "incident_address", "street_name", "city", "status", "due_date",
    "resolution_description", "resolution_action_updated_date", "community_board", "borough",
    "open_data_channel_type", "latitude", "longitude",
]


def fetch_month(month: int) -> pd.DataFrame:
    start = f"2023-{month:02d}-01T00:00:00"
    end = f"2023-{month + 1:02d}-01T00:00:00" if month < 12 else "2024-01-01T00:00:00"
    parts, offset, page = [], 0, 100_000
    while True:
        params = {"$select": ",".join(COLUMNS), "$where": f"created_date >= '{start}' AND created_date < '{end}'",
                  "$order": "unique_key", "$limit": page, "$offset": offset}
        for attempt in range(12):  # tolerate ~15 min of network loss (DNS drops seen in practice)
            try:
                r = requests.get(URL, params=params, timeout=300)
                r.raise_for_status()
                break
            except Exception as e:  # noqa: BLE001 - network: retry with backoff
                if attempt == 11:
                    raise
                wait = min(120, 5 * 2 ** attempt)
                print(f"  2023-{month:02d} offset {offset}: {type(e).__name__}, retry in {wait}s", flush=True)
                time.sleep(wait)
        df = pd.read_csv(io.StringIO(r.text), dtype=str, keep_default_na=False)
        parts.append(df)
        if len(df) < page:
            break
        offset += page
    out = pd.concat(parts, ignore_index=True)
    return out.replace({"": None})


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    total = 0
    for m in range(1, 13):
        path = RAW / f"2023-{m:02d}.parquet"
        if path.exists():
            n = pd.read_parquet(path, columns=["unique_key"]).shape[0]
        else:
            t0 = time.time()
            df = fetch_month(m)
            df.to_parquet(path, index=False)
            n = len(df)
            print(f"2023-{m:02d}: {n:,} rows in {time.time() - t0:.0f}s", flush=True)
        total += n
    print(f"total {total:,} rows")


if __name__ == "__main__":
    main()
