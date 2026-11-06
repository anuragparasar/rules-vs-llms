import csv
from pathlib import Path

import pytest

SHEET = Path(__file__).parent / "data" / "official_checks.csv"
ROWS = list(csv.DictReader(SHEET.open(encoding="utf-8"))) if SHEET.exists() else []


def test_sheet_has_30_cases():
    assert len(ROWS) == 30


ROUNDING_NOTE = "s.288A/288B"
# The portal shows tax to the paisa/rupee without s.288A/288B rounding; the most that rounding can move
# a total is Rs 5 (288B) plus a few rupees from rounding total income (288A).
ROUNDING_TOLERANCE = 5


@pytest.mark.parametrize("row", ROWS, ids=[r["id"] for r in ROWS])
def test_matches_official_calculator(row):
    if not row["official_old"] and not row["official_new"]:
        pytest.skip("official value not yet keyed in")
    for regime in ("old", "new"):
        official = row[f"official_{regime}"]
        if not official:
            continue
        ours, theirs = int(row[f"ours_{regime}"]), float(official)
        if ROUNDING_NOTE in row.get("note", "") and ours != theirs:
            assert ours % 10 == 0 and abs(ours - theirs) <= ROUNDING_TOLERANCE, (regime, ours, theirs)
        else:
            assert ours == theirs, (regime, ours, theirs)


def test_rounding_exceptions_are_rare():
    """Only rows explicitly annotated may differ, and only by statutory rounding."""
    flagged = [r["id"] for r in ROWS if ROUNDING_NOTE in r.get("note", "")]
    assert len(flagged) <= 4, flagged
