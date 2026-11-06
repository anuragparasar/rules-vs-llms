"""Implementation (b): an LLM reads the rule text on every request and computes the tax.

Input is the same structured TaxInput the engine gets (parsing is measured separately),
so this isolates "can the LLM do the computation?".

Guardrails applied here are the ones you would ship with this design:
schema-constrained JSON, clause IDs restricted to the rule text, and an internal
arithmetic consistency check. They can only flag; they cannot make the answer right.
"""
from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from . import llm
from .models import TaxInput

RULE_TEXT_DIR = Path(__file__).parent / "rule_text"

SYSTEM = """You are an Indian income-tax calculator. Compute tax for BOTH regimes using ONLY the rule
text provided. Do not use outside knowledge of tax law; if the rule text and your memory disagree,
the rule text wins. Work step by step internally, then return JSON.
Every line item must cite exactly one clause ID from the rule text, written exactly as in the
square brackets (e.g. "s.80C", "SLAB-NEW"). Amounts are rupees (integers)."""


class LLMLine(BaseModel):
    label: str
    amount: int
    clause: str


class LLMRegime(BaseModel):
    taxable_income: int
    tax_on_income: int
    rebate_87a: int
    surcharge: int
    cess: int
    total_tax: int
    line_items: list[LLMLine]


class LLMAnswer(BaseModel):
    old: LLMRegime
    new: LLMRegime


def rule_text(fy: str) -> str:
    p = RULE_TEXT_DIR / f"fy{fy.replace('-', '_')}.md"
    return p.read_text(encoding="utf-8")


def clause_ids(text: str) -> set[str]:
    return set(re.findall(r"\[([^\]\n]{2,40})\]", text))


def compute(inp: TaxInput, *, rules_fy: str | None = None, sample: int = 0, fresh: bool = False) -> tuple[LLMAnswer, dict]:
    """rules_fy lets the law-change experiment feed stale rule text on purpose."""
    text = rule_text(rules_fy or inp.fy)
    prompt = (f"<rules fy=\"{rules_fy or inp.fy}\">\n{text}\n</rules>\n\n"
              f"Taxpayer facts for FY {inp.fy} (annual rupees):\n{inp.model_dump_json(indent=1)}")
    ans, call = llm.generate(prompt, purpose="impl_b", system=SYSTEM, schema=LLMAnswer, sample=sample, fresh=fresh)
    return ans, {"latency_s": call.latency_s, "cost_usd": call.cost_usd, "guard": guard(ans, clause_ids(text))}


def guard(ans: LLMAnswer, allowed: set[str]) -> dict:
    issues = []
    for name in ("old", "new"):
        r: LLMRegime = getattr(ans, name)
        for li in r.line_items:
            if li.clause not in allowed:
                issues.append(f"{name}: unknown clause {li.clause!r}")
        expected = r.tax_on_income - r.rebate_87a + r.surcharge + r.cess
        if abs(expected - r.total_tax) > 10:
            issues.append(f"{name}: components sum to {expected}, total says {r.total_tax}")
        if r.total_tax % 10:
            issues.append(f"{name}: total not rounded per s.288B")
    return {"ok": not issues, "issues": issues}
