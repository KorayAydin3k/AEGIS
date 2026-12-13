import importlib
import json

import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_confirmation")


def test_confirmation_calendar(study):
    plan = study.protocol()
    hashes = json.loads(study.SOURCES.read_bytes())
    assert len(study.schedule(plan, hashes)) == 5
    with pytest.raises(ValueError, match="Incomplete"):
        study.schedule(plan, {})
    plan["files"][0]["filed"] = "2026-08-01"
    with pytest.raises(ValueError, match="schedule"):
        study.schedule(plan, hashes)


def test_confirmation_lock(study, tmp_path, monkeypatch):
    path = tmp_path / "plan.json"
    path.write_bytes(study.PLAN.read_bytes() + b" ")
    monkeypatch.setattr(study, "PLAN", path)
    with pytest.raises(ValueError, match="plan changed"):
        study.protocol()


def test_confirmation_evidence(study):
    d = json.loads(study.REPORT.read_bytes())
    plan = study.protocol()
    assert d["plan_sha256"] == study.LOCK and d["manifest_sha256"] == study.digest(study.SOURCES)
    for key in ("trust", "calibration", "draws"):
        assert d[key] == plan[key]
    for i, row in enumerate(d["evaluations"]):
        assert row["scored_after"] == plan["files"][i]["filed"]
        assert row["labels_filed"] == plan["files"][i+2]["filed"]
        assert row["positive_balance"] == row["unknown"] + row["labeled"]
        assert row["queue_verified"] and row["interval"][0] <= row["interval"][1]
        for k in ("review_slots", "expected_caught", "cutoff_ties", "roc_auc", "average_precision"):
            assert row["raw"][k] == row["adjusted"][k]
        change = row["adjusted"]["log_loss"] - row["raw"]["log_loss"]
        assert row["delta"] == pytest.approx(change, abs=2e-8)
    assert [r["outcome"] for r in d["evaluations"]] == plan["outcomes"]
