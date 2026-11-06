"""Generate the structured test suite (>= 200 cases per FY) with expected tax.

Expected values come from tests/oracle.py, an implementation independent of the
engine. GOLDEN cases were computed by hand (working shown) and must match the
oracle, which anchors the oracle itself.

Run: python -m project_a.tests.generate_cases
"""
from __future__ import annotations

import json
from pathlib import Path

from .oracle import oracle

DATA = Path(__file__).parent / "data"

# Hand-computed, FY 2024-25. Working in comments.
GOLDEN_2024_25 = [
    # new: 7,75,000-75,000=7,00,000; tax 5%*4L=20,000; 87A rebate 20,000 -> 0. old: 7,25,000; 12,500+20%*2,25,000=57,500; +4% = 59,800
    dict(id="G01", age=30, gross_salary=775000, expect_new=0, expect_old=59800),
    # new: taxable 7,10,000; tax 20,000+1,000=21,000; marginal relief caps at 10,000; cess 400 -> 10,400
    dict(id="G02", age=30, gross_salary=785000, expect_new=10400),
    # new: taxable 10L; 20,000+30,000=50,000; cess 2,000 -> 52,000
    dict(id="G03", age=30, gross_salary=1075000, expect_new=52000),
    # new: taxable 15L; 20,000+30,000+30,000+60,000=1,40,000; cess 5,600 -> 1,45,600
    dict(id="G04", age=30, gross_salary=1575000, expect_new=145600),
    # new: taxable 20L; 1,40,000+1,50,000=2,90,000; cess 11,600 -> 3,01,600
    dict(id="G05", age=30, gross_salary=2075000, expect_new=301600),
    # old: taxable 5L; 12,500; rebate 12,500 -> 0
    dict(id="G06", age=30, gross_salary=550000, expect_old=0),
    # old: taxable 5,00,010; 12,502; no rebate; cess 500.08 -> 13,002.08 -> s.288B 13,000
    dict(id="G07", age=30, gross_salary=550010, expect_old=13000),
    # old senior: taxable 10L; 5%*2L=10,000 + 20%*5L=1,00,000 = 1,10,000; cess 4,400 -> 1,14,400
    dict(id="G08", age=65, gross_salary=1050000, expect_old=114400),
    # old super senior: taxable 10L; 20%*5L = 1,00,000; cess 4,000 -> 1,04,000
    dict(id="G09", age=82, gross_salary=1050000, expect_old=104000),
    # old: 12L-50k=11.5L; HP loss 2L -> 9.5L; 80C 1.5L + 1B 50k + 80D 25k + parents(senior) 50k = 2.75L -> 6.75L
    #   tax 12,500 + 20%*1.75L=35,000 -> 47,500; cess 1,900 -> 49,400
    # new: 12L-75k = 11.25L; 20,000+30,000+15%*1.25L=18,750 -> 68,750; cess 2,750 -> 71,500
    dict(id="G10", age=30, gross_salary=1200000, deduction_80c=150000, deduction_80ccd_1b=50000,
         health_insurance_self_family=25000, health_insurance_parents=50000, parents_senior=True,
         home_loan_interest_self_occupied=200000, expect_old=49400, expect_new=71500),
    # HRA metro: min(3L, 3.6L-60k=3L, 50%*6L=3L)=3L. old: 12L-3L-50k=8.5L; 12,500+70,000=82,500; cess 3,300 -> 85,800
    dict(id="G11", age=30, gross_salary=1200000, basic_salary=600000, hra_received=300000, rent_paid=360000,
         metro_city=True, expect_old=85800),
    # HRA non-metro: min(3L, 3L, 40%*6L=2.4L)=2.4L. old: 12L-2.4L-50k=9.1L; 12,500+82,000=94,500; cess 3,780 -> 98,280
    dict(id="G12", age=30, gross_salary=1200000, basic_salary=600000, hra_received=300000, rent_paid=360000,
         metro_city=False, expect_old=98280),
    # new: taxable exactly 50L: 1,40,000+30%*35L=10,50,000 -> 11,90,000; no surcharge; cess 47,600 -> 12,37,600
    dict(id="G13", age=30, gross_salary=5075000, expect_new=1237600),
    # new: taxable 50,10,000: tax 11,93,000; 10% surcharge 1,19,300 but cap = 11,90,000+10,000 = 12,00,000
    #   so surcharge 7,000; cess 48,000 -> 12,48,000
    dict(id="G14", age=30, gross_salary=5085000, expect_new=1248000),
    # old: taxable 50L: 12,500+1,00,000+30%*40L=12,00,000 -> 13,12,500; cess 52,500 -> 13,65,000
    dict(id="G15", age=30, gross_salary=5050000, expect_old=1365000),
    # rent below 10% of basic -> HRA nil. old: 10L-50k=9.5L; 12,500+90,000=1,02,500; cess 4,100 -> 1,06,600
    dict(id="G16", age=30, gross_salary=1000000, basic_salary=500000, hra_received=200000, rent_paid=50000,
         metro_city=True, expect_old=106600),
    # 80C over the cap: 2L claimed -> 1.5L. old: 10L-50k-1.5L=8L; 12,500+60,000=72,500; cess 2,900 -> 75,400
    dict(id="G17", age=30, gross_salary=1000000, deduction_80c=200000, expect_old=75400),
    # salary below the standard deduction -> zero everywhere
    dict(id="G18", age=30, gross_salary=40000, expect_old=0, expect_new=0),
    # self senior -> 80D self cap 50k. old senior: 8L-50k-50k=7L; 10,000+40,000=50,000; cess 2,000 -> 52,000
    dict(id="G19", age=62, gross_salary=800000, health_insurance_self_family=60000, expect_old=52000),
]

# Note G01 old: 7,75,000-50,000 = 7,25,000; 12,500 + 20%*2,25,000 = 45,000 -> 57,500; cess 2,300 -> 59,800.

DEFAULT = dict(fy="2024-25", age=30, gross_salary=0, basic_salary=0, hra_received=0, rent_paid=0,
               metro_city=False, deduction_80c=0, deduction_80ccd_1b=0, health_insurance_self_family=0,
               health_insurance_parents=0, spouse_senior=False, parents_senior=False,
               home_loan_interest_self_occupied=0)


def _case(cid, tags, **kw):
    c = {**DEFAULT, **kw}
    return {"id": cid, "tags": tags, "input": c}


def generate(fy: str) -> list[dict]:
    cases: list[dict] = []
    n = 0

    def add(tags, **kw):
        nonlocal n
        n += 1
        cases.append(_case(f"{fy}-{n:03d}", tags, fy=fy, **kw))

    sd_new, sd_old = 75000, 50000
    if fy == "2024-25":
        new_edges = [300000, 700000, 1000000, 1200000, 1500000]
        mr_zone = [700010, 705000, 710000, 720000, 730000, 740000, 750000, 760000]
    else:
        new_edges = [400000, 800000, 1200000, 1600000, 2000000, 2400000]
        mr_zone = [1200010, 1210000, 1230000, 1250000, 1260000, 1270000, 1270590, 1275000, 1300000]
    old_edges = {30: [250000, 500000, 1000000], 65: [300000, 500000, 1000000], 85: [500000, 1000000]}
    surcharge_edges = [5000000, 10000000, 20000000, 50000000]

    # 1. New-regime slab edges (taxable = edge +/- delta), no deductions.
    for e in new_edges:
        for d in (-10, -1, 0, 1, 10, 5000):
            add(["new_slab_edge"], gross_salary=e + d + sd_new)
    # 2. Old-regime slab edges per age band.
    for age, edges in old_edges.items():
        for e in edges:
            for d in (-10, 0, 1, 10, 5000):
                add(["old_slab_edge", f"age{age}"], age=age, gross_salary=e + d + sd_old)
    # 3. Age boundaries 59/60/79/80.
    for age in (59, 60, 79, 80):
        for g in (450000, 750000, 1250000):
            add(["age_boundary"], age=age, gross_salary=g)
    # 4. 87A marginal relief zone (new regime).
    for t in mr_zone:
        add(["rebate_marginal_relief"], gross_salary=t + sd_new)
    # 5. Old 87A cliff.
    for t in (499990, 500000, 500004, 500005, 500010, 510000):
        add(["old_rebate_cliff"], gross_salary=t + sd_old)
    # 6. Surcharge thresholds and marginal relief (both regimes).
    for e in surcharge_edges:
        for d in (0, 10, 10000, 100000, 1000000):
            add(["surcharge_edge"], gross_salary=e + d + sd_new)
            add(["surcharge_edge"], gross_salary=e + d + sd_old)
    # 7. Deduction caps.
    for v in (149999, 150000, 150001, 300000):
        add(["cap_80c"], gross_salary=1200000, deduction_80c=v)
    for v in (49999, 50000, 50001):
        add(["cap_80ccd1b"], gross_salary=1200000, deduction_80c=150000, deduction_80ccd_1b=v)
    for self_amt, par_amt, ps, age, ss in [
        (25000, 0, False, 30, False), (30000, 0, False, 30, False), (30000, 0, False, 30, True),
        (60000, 0, False, 61, False), (0, 30000, False, 30, False), (0, 30000, True, 30, False),
        (0, 60000, True, 30, False), (25000, 25000, False, 30, False), (50000, 50000, True, 65, False),
        (100000, 100000, True, 65, False),
    ]:
        add(["cap_80d"], age=age, gross_salary=1100000, health_insurance_self_family=self_amt,
            health_insurance_parents=par_amt, parents_senior=ps, spouse_senior=ss)
    for v in (199999, 200000, 200001, 350000):
        add(["cap_home_loan"], gross_salary=1500000, home_loan_interest_self_occupied=v)
    # 8. HRA: each branch of the min(), metro / non-metro, rent below 10%.
    hra_grid = [
        (1200000, 600000, 300000, 360000), (1200000, 600000, 200000, 360000), (1200000, 600000, 400000, 200000),
        (1200000, 600000, 300000, 60000), (1200000, 600000, 300000, 59999), (1800000, 900000, 450000, 600000),
        (900000, 400000, 160000, 120000), (2500000, 1000000, 500000, 900000),
    ]
    for gross, basic, hra, rent in hra_grid:
        for metro in (True, False):
            add(["hra"], gross_salary=gross, basic_salary=basic, hra_received=hra, rent_paid=rent, metro_city=metro)
    # 9. Deductions exceeding GTI, tiny and zero salaries.
    for g in (0, 1, 49999, 50000, 75000, 100000, 250000):
        add(["low_income"], gross_salary=g, deduction_80c=150000)
    add(["deductions_exceed_gti"], gross_salary=300000, deduction_80c=150000, deduction_80ccd_1b=50000,
        health_insurance_self_family=25000, home_loan_interest_self_occupied=200000)
    # 10. Realistic mixed profiles where the regime choice flips.
    for g in range(800000, 3000001, 200000):
        add(["mixed_profile"], gross_salary=g, basic_salary=g // 2, hra_received=g // 5, rent_paid=g // 5,
            metro_city=True, deduction_80c=150000, deduction_80ccd_1b=50000, health_insurance_self_family=25000,
            health_insurance_parents=50000, parents_senior=True, home_loan_interest_self_occupied=200000)
        add(["mixed_profile_light"], gross_salary=g, deduction_80c=150000)

    golden = GOLDEN_2024_25 if fy == "2024-25" else GOLDEN_2025_26
    for g in golden:
        g = dict(g)
        cid = g.pop("id")
        expect = {k: g.pop(k) for k in list(g) if k.startswith("expect_")}
        c = _case(f"{fy}-{cid}", ["golden_hand_computed"], fy=fy, **g)
        c["hand_expected"] = {k.removeprefix("expect_"): v for k, v in expect.items()}
        cases.append(c)

    for c in cases:
        o = oracle(c["input"])
        c["expected"] = {"old": o["old"], "new": o["new"]}
        c["expected_taxable"] = {"old": o["old_taxable"], "new": o["new_taxable"]}
        for regime, v in c.get("hand_expected", {}).items():
            if o[regime] != v:
                raise AssertionError(f"oracle disagrees with hand-computed {c['id']} {regime}: {o[regime]} != {v}")
    return cases


# Hand-computed, FY 2025-26 (Finance Act 2025).
GOLDEN_2025_26 = [
    # new: taxable 12L; 5%*4L=20,000 + 10%*4L=40,000 = 60,000; rebate 60,000 -> 0
    dict(id="H01", age=30, gross_salary=1275000, expect_new=0),
    # new: taxable 12,10,000; 60,000+1,500=61,500; 87A marginal relief caps at 10,000; cess 400 -> 10,400
    dict(id="H02", age=30, gross_salary=1285000, expect_new=10400),
    # new: taxable 24L; 20,000+40,000+60,000+80,000+1,00,000 = 3,00,000; cess 12,000 -> 3,12,000
    dict(id="H03", age=30, gross_salary=2475000, expect_new=312000),
    # new: taxable 16L; 20,000+40,000+60,000 = 1,20,000; cess 4,800 -> 1,24,800
    dict(id="H04", age=30, gross_salary=1675000, expect_new=124800),
    # new: taxable 50L; 3,00,000 + 30%*26L=7,80,000 -> 10,80,000; cess 43,200 -> 11,23,200
    dict(id="H05", age=30, gross_salary=5075000, expect_new=1123200),
    # old regime unchanged: taxable 5L -> 0. new: taxable 4,75,000 -> 3,750 -> rebate -> 0
    dict(id="H06", age=30, gross_salary=550000, expect_old=0, expect_new=0),
    # new: taxable 12,75,000; 60,000+11,250=71,250 < excess 75,000 so no relief; cess 2,850 -> 74,100
    dict(id="H07", age=30, gross_salary=1350000, expect_new=74100),
    # old regime unchanged from FY 2024-25 (same as G10)
    dict(id="H08", age=30, gross_salary=1200000, deduction_80c=150000, deduction_80ccd_1b=50000,
         health_insurance_self_family=25000, health_insurance_parents=50000, parents_senior=True,
         home_loan_interest_self_occupied=200000, expect_old=49400),
]


def main(fys=("2024-25", "2025-26")) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    for fy in fys:
        cases = generate(fy)
        out = DATA / f"cases_fy{fy.replace('-', '_')}.json"
        out.write_text(json.dumps(cases, indent=1), encoding="utf-8")
        print(f"{out.name}: {len(cases)} cases")


if __name__ == "__main__":
    main()
