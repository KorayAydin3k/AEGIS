import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from aegis.refit_stability import REFITS, draws, measure


def test_stratified_draws():
    y = np.array([0, 1] * 20)
    a = np.array(list(draws(y, 5, 42)))
    np.testing.assert_array_equal(a, list(draws(y, 5, 42)))
    assert len(np.unique(a, axis=0)) == 5
    assert len(np.unique(a[0])) < len(y)
    for idx in a:
        np.testing.assert_array_equal(y[idx], y)
    with pytest.raises(ValueError):
        next(draws([0, 0], 1, 42))


def test_refit_queue_ties():
    y = np.array([1, 0, 1, 0])
    p = np.array([.9, .5, .5, .1])
    result = measure(y, p, np.array([1., 1., 0., 0.]), 2)
    assert result["captured"] == 1.5 and result["displaced"] == .5
    with pytest.raises(ValueError):
        measure(y, p, np.ones(4), 2)


def test_refit_report():
    r = json.loads(Path("reports/uci350-refit-stability.json").read_bytes())
    raw = Path("reports/uci350-comparison.json").read_bytes()
    assert r["comparison_sha256"] == hashlib.sha256(raw).hexdigest()
    assert r["partition"] == "validation" and r["customers"] == 6000
    assert r["refits"] == len(r["runs"]) == REFITS
    assert r["slots"] == 600 and r["reference"]["captured"] == 429
    assert r["reference"]["displaced"] == 0
    for run in r["runs"]:
        assert 0 <= run["captured"] <= r["slots"]
        assert abs(run["captured"] - 429) <= run["displaced"] + 1e-8
        assert 0 <= run["displaced"] <= r["slots"]
    for k in r["reference"]:
        np.testing.assert_allclose(r["summary"][k], np.percentile(
            [run[k] for run in r["runs"]], [5, 50, 95]))
