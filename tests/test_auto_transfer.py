"""Integrity, date cutoffs and paired tie allocation for the auto extension."""
import importlib
import json
import math

import numpy as np
import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_transfer")


def test_filing_timing(study):
    sources = json.loads(study.MANIFEST.read_bytes())
    report = json.loads(study.REPORT.read_bytes())
    assert report["manifest_sha256"] == study.digest(study.MANIFEST)
    assert set(sources) == set(study.TRUSTS)
    for pool, files in sources.items():
        study.validate_calendar(pool, files)
    files = sources["2024-1"]
    with pytest.raises(ValueError, match="publication lag"):
        study.validate_calendar("2024-1", [{**files[0], "filed": "2026-03-01"}, *files[1:]])
    with pytest.raises(ValueError, match="months"):
        study.validate_calendar("2024-1", files[1:])
    with pytest.raises(ValueError, match="trust"):
        study.validate_calendar("2024-1", [{**files[0], "url": "wrong"}, *files[1:]])


def test_each_queue(study):
    data = json.loads(study.REPORT.read_bytes())
    files = json.loads(study.MANIFEST.read_bytes())
    train = data["training"]
    assert train["labels_filed_by"] == files["2024-1"][4]["filed"]
    assert len(data["evaluations"]) == 9
    for row in data["evaluations"]:
        periods = {r["month"]: r["filed"] for r in files[row["pool"]]}
        assert train["labels_filed_by"] < row["scored_after"] == periods[row["anchor"]]
        assert row["scored_after"] < row["outcome"] + "-01"
        assert row["labels_filed"] == periods[row["outcome"]]
        assert row["positive_balance"] == row["labeled"] + row["unknown"]
        if row["pool"] != train["pool"]:
            assert row["same_trust_training_assets"] is None
        for name in ("logistic", "boosting"):
            model = row[name]
            assert model["review_slots"] == math.ceil(row["labeled"] / 10)
            assert model["expected_caught"] == pytest.approx(row["events"] * model["capture"], abs=.0001)


def test_paired_resampling_and_ties(study):
    y = np.array([1, 0, 0, 1])
    scores = np.array([.8, .8, .2, .1])
    assert study.ranked(y, scores)(np.ones(4)) == .5
    assert study.ranked(y, scores)(np.array([2, 1, 1, 0])) == pytest.approx(2/3)
    assert study.paired_interval(y, scores, scores, 36) == [0, 0]
