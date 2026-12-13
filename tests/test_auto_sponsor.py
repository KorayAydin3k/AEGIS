import importlib
import json

import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_sponsor")


def test_sponsor_sources(study):
    d = json.loads(study.REPORT.read_bytes())
    assert d["manifest_sha256"] == study.digest(study.SOURCES)
    assert d["baseline_sha256"] == study.digest(study.transfer.REPORT)
    for cik, files in json.loads(study.SOURCES.read_bytes()).items():
        study.validate(cik, files, "2026-07-15")
        with pytest.raises(ValueError):
            study.validate(cik, files, files[-1]["filed"])
        files[0]["url"] += "x"
        with pytest.raises(ValueError):
            study.validate(cik, files, "2026-07-15")


def test_sponsor_comparisons(study):
    d = json.loads(study.REPORT.read_bytes())
    base = json.loads(study.transfer.REPORT.read_bytes())
    assert set(d["pools"]) == set(study.transfer.POOLS)
    for name, pool in d["pools"].items():
        c = d["calibration"][pool["sponsor"]]
        assert c["slope"] > 0 and c["donor"] == study.DONORS[pool["sponsor"]]
        assert len(pool["evaluations"]) == 3
        for r, old in zip(pool["evaluations"], base["pools"][name]["evaluations"], strict=True):
            assert c["labels_by"] < r["scored_after"] and r["queue_verified"]
            assert r["raw"] == old["raw"] and r["exeter"] == old["adjusted"]
            assert (r["shared_assets"] is None) == (name != c["donor"])
            for key in ("expected_caught", "roc_auc", "average_precision", "cutoff_ties", "review_slots"):
                assert r["local"][key] == r["raw"][key]
            for k in ("raw", "exeter"):
                delta = r["local"]["log_loss"] - r[k]["log_loss"]
                assert r["vs_" + k]["delta"] == pytest.approx(delta, abs=2e-8)
