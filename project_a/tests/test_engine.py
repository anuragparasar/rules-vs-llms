import json
from pathlib import Path

import pytest

from project_a.engine import RulesMissing, compute, round_to_10
from project_a.models import TaxInput

DATA = Path(__file__).parent / "data"


def _cases(fy):
    p = DATA / f"cases_fy{fy.replace('-', '_')}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


ALL = [c for fy in ("2024-25", "2025-26") for c in _cases(fy)]


def test_suite_size():
    assert len(_cases("2024-25")) >= 200


@pytest.mark.parametrize("case", ALL, ids=[c["id"] for c in ALL])
def test_rupee_exact(case):
    res = compute(TaxInput(**case["input"]))
    assert res.old.total_tax == case["expected"]["old"]
    assert res.new.total_tax == case["expected"]["new"]
    assert res.old.taxable_income == case["expected_taxable"]["old"]
    assert res.new.taxable_income == case["expected_taxable"]["new"]


@pytest.mark.parametrize("case", ALL[:40], ids=[c["id"] for c in ALL[:40]])
def test_every_line_item_cites_a_clause(case):
    res = compute(TaxInput(**case["input"]))
    for r in (res.old, res.new):
        assert r.line_items[-1].kind == "total" and r.line_items[-1].amount == r.total_tax
        assert all(li.clause.strip() for li in r.line_items)


def test_unknown_fy_fails_loudly():
    with pytest.raises(ValueError):
        TaxInput(fy="2030-31", age=30, gross_salary=1)
    from project_a import engine
    with pytest.raises(RulesMissing):
        engine.load_rules("1999-00")


@pytest.mark.parametrize("amount,expected", [(0, 0), (4, 0), (4.99, 0), (5, 10), (14, 10), (15, 20), (13002.08, 13000)])
def test_rounding_288(amount, expected):
    from decimal import Decimal
    assert round_to_10(Decimal(str(amount))) == expected


def test_deterministic():
    inp = TaxInput(age=30, gross_salary=1234567, deduction_80c=99999)
    assert len({compute(inp).model_dump_json() for _ in range(10)}) == 1
