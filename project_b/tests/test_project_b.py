"""Offline tests (no LLM calls). Use one February batch from the reference period."""
import itertools

import numpy as np
import pandas as pd
import pytest

from project_b import reference
from project_b.detectors import rules, stats
from project_b.detectors.common import PROBLEMS
from project_b.detectors.llm_review import _evidence_ok
from project_b.evaluate import clean_pool, score_detection
from project_b.inject import inject
from project_b.pipeline import mixed, run
from project_b.schema import load_month


@pytest.fixture(scope="module")
def ref():
    return reference.load()


@pytest.fixture(scope="module")
def batch(ref):
    return clean_pool(reference.batches(load_month(2))[12], ref)


@pytest.mark.parametrize("p", list(PROBLEMS))
def test_injector_truth_is_real(p, batch, ref):
    cb, t = inject(batch, p, ref, rate=0.02, seed=3)
    if p == "a":
        assert set(cb.columns) != set(batch.columns)
    elif p == "b":
        assert not pd.api.types.is_numeric_dtype(cb[t.detail["column"]])
    elif p in ("e", "f"):
        assert len(cb) == len(batch) + len(t.rows) and t.detail["pairs"]
        for o, c in t.detail["pairs"]:
            assert cb.at[o, "complaint_type"] == cb.at[c, "complaint_type"]
    elif p == "h":
        r = next(iter(t.rows))
        assert cb.at[r, "closed_date"] < cb.at[r, "created_date"]
    else:
        assert t.rows
    if p not in ("a", "b", "c", "g"):  # row-level problems touch ~rate of rows, batch-level ones may touch a column
        assert len(t.rows) <= 0.03 * len(cb)


@pytest.mark.parametrize("fam,p,q", [(f, p, q) for f in ("rule", "stat") for p, q in itertools.product(PROBLEMS, PROBLEMS)])
def test_no_detector_crashes_on_any_corruption(fam, p, q, batch, ref):
    """Every detector must survive every corruption (a renamed column must not crash the ZIP check)."""
    D = rules.DETECTORS if fam == "rule" else stats.DETECTORS
    cb, _ = inject(batch, q, ref, seed=1)
    D[p](cb, ref)


@pytest.mark.parametrize("p", ["a", "b", "c", "d", "e", "h", "i", "j"])
def test_rules_catch_their_problem(p, batch, ref):
    cb, t = inject(batch, p, ref, rate=0.02, seed=9)
    al = rules.DETECTORS[p](cb, ref)
    flags = {r for a in al if a.problem == p for r in a.rows}
    det, _, _ = score_detection(p, t, flags, al)
    assert det >= 0.95


def test_stats_learned_from_dirty_data_misses_small_negative_durations(ref):
    """Documented weakness: the reference itself contains closed<created down to -4 days."""
    assert ref.duration_q[0.0005] < -86400


def test_mixed_truth_survives_insertions(batch, ref):
    cb, truths = mixed(batch, ref, seed=2, row_rate=0.005, batch_problem=None)
    from project_b.detectors.common import as_str

    for o, c in truths["e"].detail["pairs"]:
        a = as_str(cb.loc[o].drop("unique_key"))
        b = as_str(cb.loc[c].drop("unique_key"))
        assert (a == b).all()
    r = next(iter(truths["h"].rows))
    assert cb.at[r, "closed_date"] < cb.at[r, "created_date"]


def test_pipeline_quarantines_schema_failure_without_crashing(batch, ref):
    cb, _ = inject(batch, "b", ref, seed=0)
    al, _ = run(cb, ref, mode="off")
    assert any(a.problem == "b" for a in al)
    assert not any(a.family == "error" for a in al)


@pytest.mark.parametrize("evidence,ok", [
    ('Status: "Closed", Resolution Description: "The Department fixed it."', True),
    ("descriptor: Loud Music/Party; complaint_type: Illegal Parking", True),
    ("descriptor: Something Invented", False),
    ("Caller Maria Smith", False),
    ("{'complaint_type': 'Illegal Parking', 'descriptor': 'Loud Music/Party'}", True),
    ('{"status": "Closed", "descriptor": "Invented Thing"}', False),
])
def test_llm_evidence_guardrail(evidence, ok):
    line = '{"row_id": 1, "status": "Closed", "complaint_type": "Illegal Parking", "descriptor": "Loud Music/Party", "resolution_description": "The Department fixed it."}'
    assert _evidence_ok(evidence, line) is ok


def test_reference_is_not_evaluation_data(ref):
    assert reference.REF_MONTHS == (1, 2)
    assert np.isfinite(ref.dup_rate[0])
