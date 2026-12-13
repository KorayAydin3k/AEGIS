import importlib
import json

import numpy as np
import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_recalibration")


def test_calibration_publication_boundary(study):
    files = json.loads(study.SOURCES.read_bytes())
    study.validate(files, "2026-07-30", "2026-06-15")
    for i, filed in ((0, "2026-04-01"), (3, "2026-07-30")):
        bad = [dict(f) for f in files]
        bad[i]["filed"] = filed
        with pytest.raises(ValueError, match="chronology"):
            study.validate(bad, "2026-07-30", "2026-06-15")
    with pytest.raises(ValueError, match="unavailable"):
        study.validate(files, "2026-07-30", "2026-07-30")


def test_calibration_rejects_degenerate_or_decreasing_fit(study):
    z = np.arange(8, dtype=float)
    with pytest.raises(ValueError):
        study.fit(z, np.zeros(8))
    with pytest.raises(ValueError):
        study.fit(z, np.array([1, 1, 0, 1, 0, 1, 0, 0]))


def test_rank_and_tie_check(study):
    y = np.array([0, 1, 0, 1])
    raw = np.array([.1, .2, .2, .8])
    for bad in ([.2, .1, .2, .8], [.1, .2, .3, .8]):
        with pytest.raises(ValueError, match="Ranking"):
            study.compare(y, raw, np.array(bad), 1)


def test_reconcile_recalibration(study):
    d = json.loads(study.REPORT.read_bytes())
    base = json.loads(study.ex.REPORT.read_bytes())
    assert d["baseline_sha256"] == study.digest(study.ex.REPORT)
    assert d["manifest_sha256"] == study.digest(study.SOURCES)
    c = d["calibration"]
    assert c["slope"] > 0 and c["assets"] <= c["rows"]
    assert c["labels_by"] == max(f["filed"] for f in json.loads(study.SOURCES.read_bytes()))
    assert len(d["evaluations"]) == 3
    for r in d["evaluations"]:
        ref = next(a for a in base["evaluations"] if a["group"] == "strict" and a["outcome"] == r["outcome"])
        assert r["raw"] == ref["logistic"]
        assert c["labels_by"] < r["scored_after"] == ref["scored_after"]
        assert 0 <= r["shared_assets"] <= min(c["assets"], r["labeled"])
        assert r["queue_verified"] is True
        assert r["delta"] == pytest.approx(r["adjusted"]["log_loss"] - r["raw"]["log_loss"], abs=2e-8)
        assert r["interval"][0] <= r["interval"][1]
        for key in ("expected_caught", "review_slots", "cutoff_ties", "roc_auc", "average_precision"):
            assert r["raw"][key] == r["adjusted"][key]
