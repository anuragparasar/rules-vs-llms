"""Write tests/data/official_checks.csv: 30 FY 2024-25 cases to key into the Income Tax Department's
calculator (https://www.incometax.gov.in/iec/foportal/income-tax-calculator). Fill the official_* columns;
test_official_checks.py then enforces agreement for every filled row.

    python -m project_a.tests.make_official_sheet
"""
import csv
import json
from pathlib import Path

DATA = Path(__file__).parent / "data"
EXTRA = ["2024-25-008", "2024-25-016", "2024-25-055", "2024-25-073", "2024-25-086", "2024-25-095",
         "2024-25-118", "2024-25-129", "2024-25-140", "2024-25-160", "2024-25-185"]
FIELDS = ["age", "gross_salary", "basic_salary", "hra_received", "rent_paid", "metro_city", "deduction_80c",
          "deduction_80ccd_1b", "health_insurance_self_family", "health_insurance_parents", "spouse_senior",
          "parents_senior", "home_loan_interest_self_occupied"]


def main():
    cases = json.loads((DATA / "cases_fy2024_25.json").read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in cases}
    chosen = [c for c in cases if "golden_hand_computed" in c["tags"]] + [by_id[i] for i in EXTRA]
    assert len(chosen) == 30
    out = DATA / "official_checks.csv"
    existing = {}
    if out.exists():
        with out.open(encoding="utf-8") as f:
            existing = {r["id"]: r for r in csv.DictReader(f)}
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "tags", *FIELDS, "ours_old", "ours_new", "official_old", "official_new", "checked_on", "note"])
        for c in chosen:
            prev = existing.get(c["id"], {})
            w.writerow([c["id"], "|".join(c["tags"]), *[c["input"][k] for k in FIELDS], c["expected"]["old"],
                        c["expected"]["new"], prev.get("official_old", ""), prev.get("official_new", ""),
                        prev.get("checked_on", ""), prev.get("note", "")])
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
