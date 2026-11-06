"""Shared data models for every implementation (rules, LLM, compiled)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

Regime = Literal["old", "new"]
SUPPORTED_FYS = ("2024-25", "2025-26")

MAX_RUPEES = 10_000_000_000  # 1,000 crore: sanity bound, not a tax rule


class TaxInput(BaseModel):
    """Structured facts about one salaried resident individual. All amounts are annual rupees."""

    fy: str = "2024-25"
    age: int = Field(ge=18, le=120, description="Age on 31 March at the end of the FY")
    gross_salary: int = Field(ge=0, le=MAX_RUPEES, description="Gross salary incl. HRA, before any exemption")
    basic_salary: int = Field(0, ge=0, le=MAX_RUPEES, description="Basic + DA, used for HRA")
    hra_received: int = Field(0, ge=0, le=MAX_RUPEES)
    rent_paid: int = Field(0, ge=0, le=MAX_RUPEES)
    metro_city: bool = False
    deduction_80c: int = Field(0, ge=0, le=MAX_RUPEES)
    deduction_80ccd_1b: int = Field(0, ge=0, le=MAX_RUPEES)
    health_insurance_self_family: int = Field(0, ge=0, le=MAX_RUPEES)
    health_insurance_parents: int = Field(0, ge=0, le=MAX_RUPEES)
    spouse_senior: bool = False
    parents_senior: bool = False
    home_loan_interest_self_occupied: int = Field(0, ge=0, le=MAX_RUPEES)

    @model_validator(mode="after")
    def _consistent(self) -> "TaxInput":
        if self.fy not in SUPPORTED_FYS:
            raise ValueError(f"unsupported FY {self.fy}")
        if self.hra_received > self.gross_salary:
            raise ValueError("HRA received cannot exceed gross salary")
        if self.basic_salary > self.gross_salary:
            raise ValueError("basic salary cannot exceed gross salary")
        return self


class LineItem(BaseModel):
    label: str
    amount: int  # rupees; deductions are positive numbers, `kind` says how they apply
    kind: Literal["income", "exemption", "deduction", "subtotal", "tax", "rebate", "surcharge", "cess", "rounding", "total"]
    clause: str


class RegimeResult(BaseModel):
    regime: Regime
    taxable_income: int
    tax_on_income: int
    rebate_87a: int
    surcharge: int
    cess: int
    total_tax: int
    line_items: list[LineItem]


class TaxResult(BaseModel):
    fy: str
    old: RegimeResult
    new: RegimeResult
    recommended: Regime
    savings: int
