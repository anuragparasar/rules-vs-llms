"""Schema the LLM must fill. Every value travels with the verbatim quote that supports it."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Amount(BaseModel):
    value: Optional[int] = Field(None, description="Annual amount in rupees. Convert lakh/k/crore and monthly figures (x12). null if not stated.")
    quote: Optional[str] = Field(None, description="Exact substring of the user's text that states this amount. null if not stated.")


class Flag(BaseModel):
    value: Optional[bool] = None
    quote: Optional[str] = None


class Text(BaseModel):
    value: Optional[str] = None
    quote: Optional[str] = None


class Extraction(BaseModel):
    age: Amount = Field(description="Age in years (value is the age, not rupees). If a birth year is given, put the year in quote.")
    gross_salary: Amount = Field(description="Total annual gross salary / CTC / package.")
    salary_is_ctc: bool = Field(description="True if the user called the salary figure CTC or 'package' or 'LPA'.")
    basic_salary: Amount = Field(description="Annual basic salary (+DA).")
    hra_received: Amount = Field(description="Annual HRA allowance received from employer.")
    rent_paid: Amount = Field(description="Annual rent the user pays for their own accommodation.")
    rent_city: Text = Field(description="City where the user lives on rent.")
    deduction_80c: Amount = Field(description="Total of PPF, EPF (employee share), ELSS, LIC premium, home-loan principal, tuition fees, 80C.")
    deduction_80ccd_1b: Amount = Field(description="User's own NPS contribution under 80CCD(1B).")
    health_insurance_self_family: Amount = Field(description="Health insurance premium for self/spouse/children.")
    health_insurance_parents: Amount = Field(description="Health insurance premium paid for parents.")
    spouse_senior: Flag = Field(description="Is the spouse aged 60 or more?")
    parents_senior: Flag = Field(description="Is either parent aged 60 or more?")
    home_loan_interest: Amount = Field(description="Annual INTEREST paid on a home loan (not principal, not EMI).")
    home_loan_mentioned_without_interest: bool = Field(description="User has a home loan / EMI but did not give the interest amount.")
    home_is_let_out: Flag = Field(description="True if the house with the home loan is rented out to a tenant.")
    out_of_scope_income: list[str] = Field(description="Any non-salary income mentioned: capital gains, business, freelance, rental income, interest, dividends.")
    contradictions: list[str] = Field(description="Pairs of statements in the text that conflict, quoted. Empty if none.")
    mentioned_but_unquantified: list[str] = Field(description="Deductions or facts mentioned without an amount, e.g. 'pays LIC premium'.")
