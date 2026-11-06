"""Implementation (a): hand-coded rules.

The *logic* (order of computation, HRA formula, marginal relief) is code.
The *numbers* (slabs, limits, rates) live in rules/fy*.yaml with a clause on each.
A Budget that only changes numbers is a config change; a Budget that changes
structure (a new kind of relief) is a code change caught by the test suite.

All arithmetic uses Decimal; nothing is rounded until s.288A / s.288B say so.
"""
from __future__ import annotations

from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

import yaml

from .models import LineItem, Regime, RegimeResult, TaxInput, TaxResult

RULES_DIR = Path(__file__).parent / "rules"
D = Decimal


class RulesMissing(LookupError):
    """Raised (loudly) when no reviewed rule file exists for the requested FY."""


@lru_cache(maxsize=None)
def load_rules(fy: str) -> dict:
    path = RULES_DIR / f"fy{fy.replace('-', '_')}.yaml"
    if not path.exists():
        raise RulesMissing(f"No rule file for FY {fy} ({path.name}). Refusing to guess.")
    rules = yaml.safe_load(path.read_text(encoding="utf-8"))
    if rules.get("fy") != fy:
        raise RulesMissing(f"{path.name} declares fy={rules.get('fy')!r}, expected {fy!r}")
    _assert_every_rule_cited(rules)
    return rules


def _assert_every_rule_cited(node, path="rules") -> None:
    """Guardrail: a rule block without a clause is a config error, not a default."""
    if isinstance(node, dict):
        numeric = any(k in node for k in ("amount", "limit", "rate", "income_limit", "bands", "multiple"))
        if numeric and "clause" not in node:
            raise ValueError(f"{path} has numbers but no clause")
        for k, v in node.items():
            _assert_every_rule_cited(v, f"{path}.{k}")


def round_to_10(amount: Decimal) -> int:
    """s.288A / s.288B: remainder of Rs 5 or more rounds up, otherwise ignored."""
    base = (amount / 10).to_integral_value(rounding=ROUND_FLOOR) * 10
    return int(base + 10) if amount - base >= 5 else int(base)


def to_rupee(amount: Decimal) -> int:
    """Display helper only (half-up to the nearest rupee). Never fed back into the computation."""
    return int(amount.quantize(D(1), rounding=ROUND_HALF_UP))


def slab_tax(income: Decimal, slabs: list) -> Decimal:
    tax, lower = D(0), D(0)
    for upper, rate in slabs:
        upper_d = D(upper) if upper is not None else None
        if income <= lower:
            break
        top = income if upper_d is None else min(income, upper_d)
        tax += (top - lower) * D(rate)
        if upper_d is None:
            break
        lower = upper_d
    return tax


def _age_band(age: int) -> str:
    if age >= 80:
        return "super_senior_80_plus"
    if age >= 60:
        return "senior_60_to_79"
    return "below_60"


def _slabs_for(reg: dict, age: int) -> list:
    slabs = reg["slabs"]
    return slabs["all_ages"] if "all_ages" in slabs else slabs[_age_band(age)]


def hra_exemption(inp: TaxInput, cfg: dict) -> Decimal:
    if not cfg["enabled"] or inp.hra_received == 0 or inp.rent_paid == 0:
        return D(0)
    salary = D(inp.basic_salary)
    pct = D(cfg["metro_pct"] if inp.metro_city else cfg["non_metro_pct"])
    candidates = (
        D(inp.hra_received),
        D(inp.rent_paid) - D(cfg["rent_excess_over_pct_of_salary"]) * salary,
        pct * salary,
    )
    return max(D(0), min(candidates))


def _tax_with_surcharge(income: Decimal, tax: Decimal, bands: list, slabs: list, rebate_fn) -> tuple[Decimal, Decimal]:
    """Return (surcharge, marginal_relief) for tax already net of rebate."""
    applicable = [(D(t), D(r)) for t, r in bands if income > D(t)]
    if not applicable:
        return D(0), D(0)
    threshold, rate = applicable[-1]
    surcharge = tax * rate
    # Tax + surcharge at exactly the threshold (taxed at the previous band's rate).
    prev_rate = applicable[-2][1] if len(applicable) > 1 else D(0)
    tax_at_t = slab_tax(threshold, slabs)
    tax_at_t -= rebate_fn(threshold, tax_at_t)
    cap = tax_at_t * (1 + prev_rate) + (income - threshold)
    if tax + surcharge > cap:
        relief = tax + surcharge - cap
        return surcharge - relief, relief
    return surcharge, D(0)


def compute_regime(inp: TaxInput, regime: Regime) -> RegimeResult:
    rules = load_rules(inp.fy)
    reg = rules["regimes"][regime]
    items: list[LineItem] = []

    def add(label, amount, kind, clause):
        # Display to the rupee; the exact Decimal is what flows into the next step.
        items.append(LineItem(label=label, amount=to_rupee(D(amount)), kind=kind, clause=clause))

    gross = D(inp.gross_salary)
    add("Gross salary", gross, "income", "s.17(1)")

    hra = hra_exemption(inp, reg["hra_exemption"])
    if hra:
        add("HRA exemption", hra, "exemption", reg["hra_exemption"]["clause"])

    sd_cfg = reg["standard_deduction"]
    std = min(D(sd_cfg["amount"]), max(D(0), gross - hra))
    add("Standard deduction", std, "deduction", sd_cfg["clause"])
    salary_income = max(D(0), gross - hra - std)

    hl_cfg = reg["home_loan_interest_self_occupied"]
    hp_loss = D(0)
    if hl_cfg["enabled"] and inp.home_loan_interest_self_occupied:
        hp_loss = min(D(inp.home_loan_interest_self_occupied), D(hl_cfg["limit"]))
        add("Home-loan interest, self-occupied house (loss from house property)", hp_loss, "deduction", hl_cfg["clause"])
    gti = max(D(0), salary_income - hp_loss)
    add("Gross total income", gti, "subtotal", "s.14, s.71")

    ded = reg["deductions"]
    via = D(0)
    if ded["s80c"]["enabled"] and inp.deduction_80c:
        amt = min(D(inp.deduction_80c), D(ded["s80c"]["limit"]))
        via += amt
        add("Deduction u/s 80C", amt, "deduction", ded["s80c"]["clause"])
    if ded["s80ccd_1b"]["enabled"] and inp.deduction_80ccd_1b:
        amt = min(D(inp.deduction_80ccd_1b), D(ded["s80ccd_1b"]["limit"]))
        via += amt
        add("Deduction u/s 80CCD(1B) (NPS)", amt, "deduction", ded["s80ccd_1b"]["clause"])
    if ded["s80d"]["enabled"] and (inp.health_insurance_self_family or inp.health_insurance_parents):
        c = ded["s80d"]
        self_senior = inp.age >= 60 or inp.spouse_senior
        self_cap = c["self_family_senior_limit"] if self_senior else c["self_family_limit"]
        par_cap = c["parents_senior_limit"] if inp.parents_senior else c["parents_limit"]
        amt = min(D(inp.health_insurance_self_family), D(self_cap)) + min(D(inp.health_insurance_parents), D(par_cap))
        via += amt
        add("Deduction u/s 80D (health insurance)", amt, "deduction", c["clause"])
    if via > gti:
        add("Chapter VI-A deductions limited to gross total income", via - gti, "rounding", reg["deductions_capped_at_gti_clause"])
        via = gti

    total_income = D(round_to_10(gti - via))
    add("Total income (rounded)", total_income, "subtotal", rules["rounding"]["total_income"]["clause"])

    slabs = _slabs_for(reg, inp.age)
    tax = slab_tax(total_income, slabs)
    add("Income-tax on total income", tax, "tax", reg["slabs"]["clause"])

    rb = reg["rebate_87a"]

    def rebate_for(income: Decimal, t: Decimal) -> Decimal:
        if income <= D(rb["income_limit"]):
            return min(t, D(rb["max_rebate"]))
        if rb["marginal_relief"]:
            excess = income - D(rb["income_limit"])
            return max(D(0), t - excess)
        return D(0)

    rebate = rebate_for(total_income, tax)
    if rebate:
        add("Rebate u/s 87A" + (" (marginal relief)" if total_income > D(rb["income_limit"]) else ""), rebate, "rebate", rb["clause"])
    tax_after_rebate = tax - rebate

    sc = reg["surcharge"]
    surcharge, relief = _tax_with_surcharge(total_income, tax_after_rebate, sc["bands"], slabs, rebate_for)
    if surcharge or relief:
        add("Surcharge", surcharge + relief, "surcharge", sc["clause"])
    if relief:
        add("Marginal relief on surcharge", relief, "rebate", sc["marginal_relief_clause"])

    cess = (tax_after_rebate + surcharge) * D(rules["cess"]["rate"])
    if cess:
        add("Health and Education Cess @4%", cess, "cess", rules["cess"]["clause"])

    raw_total = tax_after_rebate + surcharge + cess
    total = round_to_10(raw_total)
    if D(total) != raw_total:
        add("Rounding of tax payable", abs(D(total) - raw_total), "rounding", rules["rounding"]["tax_payable"]["clause"])
    add("Total tax payable", total, "total", rules["rounding"]["tax_payable"]["clause"])

    return RegimeResult(
        regime=regime,
        taxable_income=int(total_income),
        tax_on_income=to_rupee(tax),
        rebate_87a=to_rupee(rebate),
        surcharge=to_rupee(surcharge),
        cess=to_rupee(cess),
        total_tax=total,
        line_items=items,
    )


def compute(inp: TaxInput) -> TaxResult:
    old, new = compute_regime(inp, "old"), compute_regime(inp, "new")
    recommended = "old" if old.total_tax < new.total_tax else "new"  # tie -> new (the default regime)
    return TaxResult(fy=inp.fy, old=old, new=new, recommended=recommended, savings=abs(old.total_tax - new.total_tax))
