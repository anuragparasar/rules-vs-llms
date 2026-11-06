"""Independent reference implementation used ONLY to generate expected values.

Deliberately shares no code or config with engine.py: numbers are hard-coded,
arithmetic uses fractions.Fraction, the structure is a flat if/else. If both
this and the engine agree on hundreds of edge cases, and both agree with the
hand-computed golden cases, the chance they share the same bug is small.
"""
from fractions import Fraction as F


def _r10(x: F) -> int:
    whole = int(x // 10) * 10
    return whole + 10 if x - whole >= 5 else whole


def _bands(income, bands):
    tax, prev = F(0), 0
    for upto, rate in bands:
        if income > prev:
            tax += (min(income, upto) - prev) * F(rate)
        prev = upto
    return tax


INF = 10**15
LAW = {
    "2024-25": {
        "old_sd": 50000,
        "new_sd": 75000,
        "old_below60": [(250000, 0), (500000, F(5, 100)), (1000000, F(20, 100)), (INF, F(30, 100))],
        "old_60": [(300000, 0), (500000, F(5, 100)), (1000000, F(20, 100)), (INF, F(30, 100))],
        "old_80": [(500000, 0), (1000000, F(20, 100)), (INF, F(30, 100))],
        "new": [(300000, 0), (700000, F(5, 100)), (1000000, F(10, 100)), (1200000, F(15, 100)),
                (1500000, F(20, 100)), (INF, F(30, 100))],
        "old_rebate": (500000, 12500),
        "new_rebate": (700000, 25000),
    },
}
# Finance Act 2025: new-regime slabs and 87A rebate change; old regime, standard deduction,
# surcharge and cess unchanged.
LAW["2025-26"] = {
    **LAW["2024-25"],
    "new": [(400000, 0), (800000, F(5, 100)), (1200000, F(10, 100)), (1600000, F(15, 100)),
            (2000000, F(20, 100)), (2400000, F(25, 100)), (INF, F(30, 100))],
    "new_rebate": (1200000, 60000),
}


def _surcharge_rate(income, regime):
    if income > 50000000:
        return F(37, 100) if regime == "old" else F(25, 100)
    if income > 20000000:
        return F(25, 100)
    if income > 10000000:
        return F(15, 100)
    if income > 5000000:
        return F(10, 100)
    return F(0)


def _thresholds(regime):
    return [5000000, 10000000, 20000000] + ([50000000] if regime == "old" else [])


def _tax_before_cess(ti, regime, age, law):
    if regime == "new":
        bands = law["new"]
    elif age >= 80:
        bands = law["old_80"]
    elif age >= 60:
        bands = law["old_60"]
    else:
        bands = law["old_below60"]
    t = _bands(ti, bands)
    limit, cap = law[f"{regime}_rebate"]
    if ti <= limit:
        t -= min(t, cap)
    elif regime == "new" and t > ti - limit:
        t = F(ti - limit)
    s = t * _surcharge_rate(ti, regime)
    crossed = [th for th in _thresholds(regime) if ti > th]
    if crossed:
        th = crossed[-1]
        at_th = _tax_before_cess(th, regime, age, law)  # includes the lower surcharge
        if t + s > at_th + (ti - th):
            s = at_th + (ti - th) - t
    return t + s


def oracle(case: dict) -> dict:
    law = LAW[case.get("fy", "2024-25")]
    age = case["age"]
    gross = case["gross_salary"]
    out = {}
    for regime in ("old", "new"):
        hra = 0
        if regime == "old" and case.get("hra_received") and case.get("rent_paid"):
            basic = case.get("basic_salary", 0)
            pct = F(1, 2) if case.get("metro_city") else F(2, 5)
            hra = max(F(0), min(F(case["hra_received"]), case["rent_paid"] - F(basic, 10), pct * basic))
        sd = min(law[f"{regime}_sd"], max(F(0), gross - hra))
        income = max(F(0), gross - hra - sd)
        if regime == "old":
            income = max(F(0), income - min(case.get("home_loan_interest_self_occupied", 0), 200000))
            senior_self = age >= 60 or case.get("spouse_senior", False)
            ded = (
                min(case.get("deduction_80c", 0), 150000)
                + min(case.get("deduction_80ccd_1b", 0), 50000)
                + min(case.get("health_insurance_self_family", 0), 50000 if senior_self else 25000)
                + min(case.get("health_insurance_parents", 0), 50000 if case.get("parents_senior") else 25000)
            )
            income = max(F(0), income - ded)
        ti = _r10(income)
        out[regime] = _r10(_tax_before_cess(ti, regime, age, law) * F(104, 100))
        out[f"{regime}_taxable"] = ti
    return out
