import importlib
import json
from urllib.error import URLError

import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_transport")


def test_transport_reconciles(study):
    d = json.loads(study.REPORT.read_bytes())
    assert d["calibration"] == study.frozen.protocol()["calibration"]
    assert d["calibration_sha256"] == study.digest(study.calibration.REPORT)
    assert set(d["pools"]) == set(study.POOLS)
    for pool, data in d["pools"].items():
        folder, files, refs, sha = study.reference(pool, d["calibration"]["labels_by"])
        assert data["sha256"] == sha
        assert data["source"] == folder.parts[0]
        assert len(data["evaluations"]) == 3
        for i, (row, ref) in enumerate(zip(data["evaluations"], refs)):
            assert row["raw"] == ref["logistic"]
            assert row["scored_after"] == files[i]["filed"]
            assert row["outcome"] == files[i+2]["month"]
            assert row["labels_filed"] == files[i+2]["filed"]
            assert row["queue_verified"] is True
            assert row["labeled"] + row["unknown"] == row["positive_balance"]
            for key in ("expected_caught", "cutoff_ties", "review_slots", "average_precision", "roc_auc"):
                assert row["adjusted"][key] == row["raw"][key]
            assert row["delta"] == pytest.approx(row["adjusted"]["log_loss"] - row["raw"]["log_loss"], abs=2e-8)
            assert row["interval"][0] <= row["interval"][1]


def test_fallback_keeps_original_digest(study, monkeypatch, tmp_path):
    f = json.loads(study.base.MANIFEST.read_bytes())["2024-3"][1]
    def fetch(folder, source, download):
        if source["url"] == f["url"]:
            raise URLError("unavailable")
        return source
    monkeypatch.setattr(study, "obtain", fetch)
    alternate = study.exhibit(tmp_path, f, True)
    assert alternate["sha256"] == f["sha256"]
    assert "000110465926097644/" in alternate["url"]
    with pytest.raises(URLError):
        study.exhibit(tmp_path, f, False)
