import importlib.util
import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest

spec = importlib.util.spec_from_file_location("panel", Path("benchmarks/auto_panel.py"))
panel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)


def test_pilot_release_calendar_and_totals():
    d = json.loads(panel.REPORT.read_bytes())
    assert panel.digest(panel.SOURCES) == d["source_manifest_sha256"]
    months = d["monthly"]
    assert sum(m["rows"] for m in months) == 180420
    assert months[2]["filed"] < months[3]["filed"] < d["test"]["outcome"] + "-01"
    for group in ("train", "test"):
        t = d[group]
        assert t["positive_balance"] == t["labeled"] + t["unknown"]
    assert d["repeated_assets"] == d["test"]["labeled"]
    for m in d["models"].values():
        assert m["expected_caught"] == pytest.approx(m["capture"] * d["test"]["events"], abs=.0001)


def test_intermediate_events_do_not_redefine_target():
    anchor = {k: (10, None, 0) for k in "abcd"}
    anchor["e"] = (0, 0, 0)
    interim = {"a": (0, None, 10)}
    later = {"a": (0, None, 0), "b": (0, None, 1), "c": (0, None, None)}
    x, y, ids, counts = panel.cohort(anchor, interim, later)
    assert ids == {"a", "b"} and y.tolist() == [0, 1]
    assert counts["unknown"] == 2 and counts["intervening_positive_chargeoffs"] == 1
    assert x[:, 1].tolist() == [1, 1]


def test_cutoff_ties():
    metrics = panel.evaluate(np.array([0, 1, 0, 1]), np.array([.1, .8, .8, .2]))
    assert metrics["review_slots"] == 1
    assert metrics["expected_caught"] == .5


def test_duplicate_asset_rejected(tmp_path):
    xml = tmp_path / "example.xml"
    row = "<assets><assetNumber>1</assetNumber><reportingPeriodEndingDate>05-31-2026</reportingPeriodEndingDate></assets>"
    xml.write_text(f'<assetData xmlns="{panel.NS[1:-1]}">{row}{row}</assetData>')
    with pytest.raises(ValueError, match="Duplicate"):
        panel.read_month(xml, date(2026, 5, 31))
