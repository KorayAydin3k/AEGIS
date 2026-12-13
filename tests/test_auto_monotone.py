import importlib
import json

import numpy as np
import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_monotone")


def test_monotonicity_at_fixed_balance(study):
    rng = np.random.default_rng(39)
    x = np.column_stack((rng.integers(0, 181, 3000), np.zeros(3000), rng.normal(9, 1, 3000)))
    model = study.fit(x, (x[:, 0] + rng.normal(0, 50, 3000) > 100).astype(int))
    for balance in (7, 9, 11):
        grid = np.column_stack((np.arange(181), np.zeros(181), np.full(181, balance)))
        scores = model.predict_proba(grid)[:, 1]
        assert scores[-1] > scores[0]
        assert np.all(np.diff(scores) >= -1e-12)


def test_reconcile_challenger(study):
    d = json.loads(study.REPORT.read_bytes())
    ext = json.loads(study.external.REPORT.read_bytes())
    ref = json.loads(study.external.base.REPORT.read_bytes())
    shift = json.loads((study.ROOT / "reports/auto-shift.json").read_bytes())
    assert d["external_sha256"] == study.digest(study.external.REPORT)
    assert d["reference_sha256"] == study.digest(study.external.base.REPORT)
    assert d["training"] == ext["training"]
    assert d["config"] == dict(ext["boosting"], monotonic_cst=[1, 0, 0])
    assert len(d["evaluations"]) == 9
    for r in d["evaluations"]:
        month, group = r["outcome"], r["group"]
        a = next(v for v in ext["evaluations"] if v["outcome"] == month)
        if group == "reference":
            a = next(v for v in ref["evaluations"] if v["pool"] == "2024-1" and v["outcome"] == month)
        elif group == "sensitivity":
            a = a[group]
        band = next(b for b in shift["months"][month][group]["bands"] if b["band"] == "60–89")
        assert r["band_events"] == band["events"]
        for k in ("logistic", "boosting"):
            assert r[k] == a[k]
            assert r["band_caught"][k] == pytest.approx(band[k]["caught"], abs=.00006)
            assert r[k]["review_slots"] == r["monotone"]["review_slots"]
            c = r["vs_" + k]
            assert c["interval"][0] <= c["interval"][1]
            assert c["delta"] == round(r["monotone"]["expected_caught"] - r[k]["expected_caught"], 4)
