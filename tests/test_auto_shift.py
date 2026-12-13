import importlib
import json
import math

import numpy as np
import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_shift")


def test_tie_budget(study):
    w = study.weights(np.array([4, 2, 2, 2] + [1]*7))
    np.testing.assert_allclose(w, [1, 1/3, 1/3, 1/3] + [0]*7)


def test_missing_status_separate(study):
    x = np.array([[d, 0, 1] for d in (0, 29, 30, 60, 90, 120)] + [[0, 1, 1]])
    assert [b["n"] for b in study.profile(x, np.ones(7), None)["bands"]] == [1]*7


def test_shift_reconciles(study):
    d = json.loads(study.REPORT.read_bytes())
    assert d["external_sha256"] == study.digest(study.external.REPORT)
    assert d["reference_sha256"] == study.digest(study.external.base.REPORT)
    ref = json.loads(study.external.base.REPORT.read_bytes())
    assert d["training"]["n"] == ref["training"]["rows"]
    for r in json.loads(study.external.REPORT.read_bytes())["evaluations"]:
        same = next(a for a in ref["evaluations"] if a["pool"] == "2024-1" and a["outcome"] == r["outcome"])
        for mode, a in (("reference", same), ("strict", r), ("sensitivity", r["sensitivity"])):
            rows = d["months"][r["outcome"]][mode]["bands"]
            assert sum(b["n"] for b in rows) == a["labeled"]
            assert sum(b["events"] for b in rows) == a["events"]
            for k in ("logistic", "boosting"):
                assert math.isclose(sum(b[k]["slots"] for b in rows), a[k]["review_slots"], abs_tol=1e-5)
                assert math.isclose(sum(b[k]["caught"] for b in rows), a[k]["expected_caught"], abs_tol=6e-5)
