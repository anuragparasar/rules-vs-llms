"""Deterministic validation of an LLM extraction: grounding, completeness, contradictions.

Policy: ask instead of guess, but only ask when the answer can change the tax.
For unknown yes/no facts (metro city, senior parents/spouse) and unknown age,
the engine is run under every possibility. If the totals agree, nothing is asked.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

from ..engine import compute
from ..guardrails import age_grounded, amount_grounded, is_metro, quote_in_text
from ..models import TaxInput
from .schema import Extraction

AMOUNT_FIELDS = {
    "gross_salary": "gross salary",
    "basic_salary": "basic salary",
    "hra_received": "HRA received",
    "rent_paid": "rent paid",
    "deduction_80c": "80C investments (PPF/EPF/ELSS/LIC etc.)",
    "deduction_80ccd_1b": "own NPS contribution (80CCD(1B))",
    "health_insurance_self_family": "health insurance premium for self/family",
    "health_insurance_parents": "health insurance premium for parents",
    "home_loan_interest": "home-loan interest",
}
ENGINE_NAME = {"home_loan_interest": "home_loan_interest_self_occupied"}


@dataclass
class Question:
    key: str
    text: str


@dataclass
class Validation:
    tax_input: dict | None = None
    questions: list[Question] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    ungrounded: list[str] = field(default_factory=list)


def _fy_end_year(fy: str) -> int:
    return int(fy[:4]) + 1


def validate(ex: Extraction, user_text: str, fy: str, acks: set[str], oos_flags: list[str]) -> Validation:
    v = Validation()
    q = v.questions
    vals: dict = {"fy": fy}

    # 1. Out-of-scope income: tell the user, require an explicit OK to continue salary-only.
    oos = sorted(set(oos_flags) | {s for s in ex.out_of_scope_income if s})
    if ex.home_is_let_out.value:
        oos.append("let-out house property")
    if oos and "out_of_scope" not in acks:
        q.append(Question("out_of_scope", "I can only calculate tax on salary income. I will leave out: "
                          + "; ".join(oos) + ". Reply 'ok' to continue with salary only, or 'no' to stop."))

    # 2. Amounts: must be grounded in a verbatim user quote.
    for name, label in AMOUNT_FIELDS.items():
        a = getattr(ex, name)
        if a.value is None:
            continue
        if name == "home_loan_interest" and ex.home_is_let_out.value:
            continue
        if a.value < 0 or not amount_grounded(a.value, a.quote, user_text):
            v.ungrounded.append(name)
            q.append(Question(f"confirm:{name}", f"Please type your annual {label} as a number (e.g. 1,50,000), or 0 if none."))
            continue
        vals[ENGINE_NAME.get(name, name)] = a.value

    # 3. Required facts.
    if ex.gross_salary.value is None:
        q.append(Question("gross_salary", "What is your total annual gross salary (before any deductions)?"))
    elif ex.salary_is_ctc and "ctc" not in acks:
        q.append(Question("ctc", "You gave a CTC/package figure. Tax is on gross salary, which excludes the employer's PF "
                          "contribution and gratuity. What is your annual gross salary (as in Form 16 / payslips)? "
                          "If it is the same as the figure you gave, reply 'same'."))

    age = None
    if ex.age.value is not None:
        if age_grounded(ex.age.value, ex.age.quote, user_text, _fy_end_year(fy)) and 18 <= ex.age.value <= 120:
            age = ex.age.value
        else:
            v.ungrounded.append("age")

    # 4. HRA needs rent, HRA, basic and city.
    rent, hra = vals.get("rent_paid"), vals.get("hra_received")
    if rent and hra is None and "confirm:hra_received" not in {x.key for x in q}:
        q.append(Question("hra_received", "You pay rent. How much HRA does your employer pay you per year? (0 if none)"))
    if hra and rent is None and "confirm:rent_paid" not in {x.key for x in q}:
        q.append(Question("rent_paid", "You receive HRA. How much rent do you pay per year? (0 if you don't pay rent)"))
    if rent and hra and not vals.get("basic_salary") and "confirm:basic_salary" not in {x.key for x in q}:
        q.append(Question("basic_salary", "HRA exemption depends on basic salary. What is your annual basic salary (+ DA)?"))

    # 5. Home loan mentioned without interest.
    if ex.home_loan_mentioned_without_interest and "home_loan_interest_self_occupied" not in vals and not ex.home_is_let_out.value:
        q.append(Question("home_loan_interest", "You mentioned a home loan. How much INTEREST did you pay this year "
                          "(see your lender's interest certificate)? Only interest counts, not the full EMI."))

    for item in ex.mentioned_but_unquantified:
        if item:
            q.append(Question(f"unquantified:{item[:40].lower()}", f"You mentioned '{item}'. What is the annual amount? (0 to ignore)"))

    # 6. Contradictions: deterministic ones + those the LLM quoted (only if the quotes are real).
    if vals.get("hra_received", 0) > vals.get("gross_salary", 10**18):
        q.append(Question("contradiction:hra", "Your HRA is larger than your gross salary. Which figure is wrong?"))
    if vals.get("basic_salary", 0) > vals.get("gross_salary", 10**18):
        q.append(Question("contradiction:basic", "Your basic salary is larger than your gross salary. Which figure is wrong?"))
    for c in ex.contradictions:
        if c:
            q.append(Question(f"contradiction:{c[:40].lower()}", f"Your message seems to conflict: {c}. Which is correct?"))

    if q or "gross_salary" not in vals:
        return v

    # 7. Unknowns that may not matter: try every possibility, ask only if the tax differs.
    city = ex.rent_city.value if ex.rent_city.value and quote_in_text(ex.rent_city.quote, user_text) else None
    unknown: dict[str, list] = {}
    if city:
        vals["metro_city"] = is_metro(city)
    elif rent and hra:
        unknown["metro_city"] = [True, False]
    for flag in ("parents_senior", "spouse_senior"):
        f = getattr(ex, flag)
        if f.value is not None and quote_in_text(f.quote, user_text):
            vals[flag] = f.value
        else:
            unknown[flag] = [True, False]
    if age is not None:
        vals["age"] = age
    else:
        unknown["age"] = [30, 60, 80]

    outcomes = {}
    for combo in product(*unknown.values()):
        trial = {**vals, **dict(zip(unknown, combo))}
        try:
            r = compute(TaxInput(**trial))
        except ValueError as e:
            q.append(Question("invalid", f"These figures don't add up ({e}). Please re-check them."))
            return v
        outcomes[combo] = (r.old.total_tax, r.new.total_tax)
    matters = {k for i, k in enumerate(unknown) if _varies(outcomes, i)}
    ask = {
        "age": "How old will you be on 31 March " + str(_fy_end_year(fy)) + "? (It changes old-regime slabs.)",
        "metro_city": "Which city do you live in on rent? (HRA exemption is 50% of basic in Delhi, Mumbai, Kolkata, Chennai; 40% elsewhere.)",
        "parents_senior": "Is either of your parents aged 60 or above? (It raises the 80D limit for their premium.)",
        "spouse_senior": "Is your spouse aged 60 or above? (It raises the 80D limit for your family premium.)",
    }
    for k in unknown:
        if k in matters:
            q.append(Question(k, ask[k]))
        else:
            vals[k] = unknown[k][0]
            if k == "age":
                v.assumptions.append("Age not given; it does not change your tax at this income.")
    if q:
        return v

    for name, label in AMOUNT_FIELDS.items():
        if ENGINE_NAME.get(name, name) not in vals and name not in ("basic_salary", "hra_received", "rent_paid"):
            v.assumptions.append(f"No {label} mentioned: taken as Rs 0.")
    v.tax_input = TaxInput(**vals).model_dump()
    return v


def _varies(outcomes: dict, i: int) -> bool:
    """Does changing only position i of the combo ever change the result?"""
    for c, o in outcomes.items():
        for c2, o2 in outcomes.items():
            if all(a == b for j, (a, b) in enumerate(zip(c, c2)) if j != i) and c[i] != c2[i] and o != o2:
                return True
    return False
