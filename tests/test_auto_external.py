import importlib
import json

import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("auto_external")


def test_external_sources(study):
    files = json.loads(study.MANIFEST.read_bytes())
    d = json.loads(study.REPORT.read_bytes())
    assert d["reference_sha256"] == study.digest(study.base.REPORT)
    assert d["manifest_sha256"] == study.digest(study.MANIFEST)
    cutoff = d["training"]["labels_filed_by"]
    study.validate(files, cutoff)
    with pytest.raises(ValueError, match="chronology"):
        study.validate(files, files[0]["filed"])
    with pytest.raises(ValueError, match="trust"):
        study.validate([{**files[0], "url": files[1]["url"]}, *files[1:]], cutoff)
    for i, r in enumerate(d["evaluations"]):
        assert r["scored_after"] == files[i]["filed"]
        assert r["labels_filed"] == files[i+2]["filed"]
        assert r["events"] == r["sensitivity"]["events"]
        assert r["unknown"] == r["omitted"] + r["sensitivity"]["unknown"]


def test_omitted_is_distinct_from_absent_and_negative(study):
    months = {1: {k: (10, 0, None) for k in "abcde"}, 2: {},
              3: {"a": (0, 1, 4), "b": (1, 0, None), "c": (2, 0, -1), "d": (2, 0, 0)}}
    assert study.sample(months, 1)[2] == {"a", "d"}
    assert study.sample(months, 1, True)[2] == {"a", "b", "d"}
    assert months[3]["b"][2] is None
