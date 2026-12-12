import json
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
derive = runpy.run_path(str(ROOT / "benchmarks/sba_temporal_sensitivity.py"))["derive"]
RAW = (ROOT / "reports/sba-challengers.json").read_bytes()


def test_temporal_report_replays():
    report = derive(RAW)
    assert report == json.loads((ROOT / "reports/sba-temporal-sensitivity.json").read_bytes())
    assert [p["gap"] for p in report["periods"]] == [7, 8, 17]
    assert [p["hist_boost_term_gain"] for p in report["periods"]] == [754, 433, 245]
    assert [p["gap"] for p in report["omissions"]] == [25, 24, 15]
    assert report["omissions"][0]["capture_gap_pp"] == pytest.approx(2500 / (932 + 614))


@pytest.mark.parametrize("key,value", [("reviewed", 0), ("caught", None), ("caught", 1158)])
def test_invalid_queue(key, value):
    data = json.loads(RAW)
    data["periods"][0]["models"]["hist_boost"][key] = value
    with pytest.raises(ValueError, match="queue"):
        derive(json.dumps(data).encode())


def test_incomplete_history():
    data = json.loads(RAW)
    data["periods"].pop()
    with pytest.raises(ValueError, match="windows"):
        derive(json.dumps(data).encode())
