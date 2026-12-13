import importlib
import json
import math

import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_frozen")


def test_frozen_sources(study):
    plan = study.protocol()
    files = json.loads(study.SOURCES.read_bytes())
    study.validate(files, plan)
    for key, value, reason in (
        ("filed", "2026-08-01", "chronology"),
        ("url", files[0]["url"].replace("2013062", "2005087"), "trust"),
    ):
        with pytest.raises(ValueError, match=reason):
            study.validate([{**files[0], key: value}, *files[1:]], plan)
    with pytest.raises(ValueError, match="sequence"):
        study.validate(files[1:], plan)
    plan["calibration"]["labels_by"] = files[0]["filed"]
    with pytest.raises(ValueError, match="chronology"):
        study.validate(files, plan)


def test_frozen_report(study):
    plan = study.protocol()
    source = json.loads(study.original.REPORT.read_bytes())
    report = json.loads(study.REPORT.read_bytes())
    assert report["pool"] == plan["pool"] != source["pool"]
    assert report["calibration"] == plan["calibration"] == source["calibration"]
    assert report["calibration_sha256"] == study.digest(study.original.REPORT)
    assert report["manifest_sha256"] == study.digest(study.SOURCES)
    assert report["plan_sha256"] == study.LOCK
    files = json.loads(study.SOURCES.read_bytes())
    assert [r["outcome"] for r in report["evaluations"]] == plan["outcomes"]
    for i, r in enumerate(report["evaluations"]):
        assert r["queue_verified"] is True
        assert r["scored_after"] == files[i]["filed"]
        assert r["labels_filed"] == files[i+2]["filed"]
        assert r["unknown"] + r["labeled"] == r["positive_balance"]
        assert r["raw"]["review_slots"] == math.ceil(r["labeled"]/10)
        for k in ("review_slots", "expected_caught", "cutoff_ties", "roc_auc", "average_precision"):
            assert r["raw"][k] == r["adjusted"][k]
        assert r["interval"][0] <= r["interval"][1]
        assert r["delta"] == pytest.approx(r["adjusted"]["log_loss"] - r["raw"]["log_loss"], abs=2e-8)
