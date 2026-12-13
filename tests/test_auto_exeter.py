import importlib
import json
import math

import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_exeter")


def test_locked_exeter(study):
    plan = study.protocol()
    files = json.loads(study.SOURCES.read_bytes())
    report = json.loads(study.REPORT.read_bytes())
    prior = json.loads(study.prior.REPORT.read_bytes())
    assert report["training"] == prior["training"]
    assert report["config"] == prior["config"]
    assert report["pool"] == plan["pool"]
    assert report["manifest_sha256"] == study.digest(study.SOURCES)
    assert report["plan_sha256"] == study.LOCK
    cutoff = report["training"]["labels_filed_by"]
    study.validate(files, plan, cutoff)
    with pytest.raises(ValueError, match="chronology"):
        study.validate(files, plan, files[0]["filed"])
    with pytest.raises(ValueError, match="exhibit"):
        study.validate([{**files[0], "url": files[0]["url"].replace("2005087", "2004812")}, *files[1:]], plan, cutoff)
    with pytest.raises(ValueError, match="months"):
        study.validate(files[:-1], plan, cutoff)


def test_exeter_queues(study):
    rows = json.loads(study.REPORT.read_bytes())["evaluations"]
    assert len(rows) == 6
    for i, month in enumerate(study.protocol()["outcomes"]):
        a, b = rows[2*i:2*i+2]
        assert (a["group"], b["group"]) == ("strict", "sensitivity")
        assert a["outcome"] == b["outcome"] == month
        assert a["events"] >= b["events"]
        assert a["positive_balance"] == b["positive_balance"]
        assert b["unknown"] >= a["unknown"] >= 0
        for r in (a, b):
            assert r["positive_balance"] == r["unknown"] + r["labeled"]
            for k in ("logistic", "boosting", "monotone"):
                assert r[k]["review_slots"] == math.ceil(r["labeled"]/10)
                assert 0 <= r["band_caught"][k] <= min(r["band_events"], r[k]["expected_caught"])
                if k != "monotone":
                    c = r["vs_" + k]
                    assert c["interval"][0] <= c["interval"][1]
                    assert c["delta"] == round(r["monotone"]["expected_caught"] - r[k]["expected_caught"], 4)


def test_zero_balance_rule(study):
    target = {i: (b, 0, c) for i, (b, c) in enumerate(
        [(0, 100), (10, 1), (1, -2), (5, None), (None, 8), (-1, 9), (0, 0)])}
    result = study.zero_balance_target(target)
    assert {i: v[2] for i, v in result.items()} == {0: 100, 1: 0, 2: -2, 3: None, 6: 0}
    assert target[1][2] == 1
