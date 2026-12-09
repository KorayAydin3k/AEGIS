"""Checks for the v1 vs v2 fixed-capacity comparison on the frozen test cohort.

Both models use identical frozen hyperparameters; only training data size differs
(v1: train 18,000; v2: train 24,000). Regeneration requires the UCI download and
both artefacts. These tests verify structure and bounds only.
"""
from pathlib import Path

import pytest


@pytest.mark.skipif(
    not Path("reports/uci350-capacity-v2.json").exists(),
    reason="capacity-v2 report not generated locally (run make capacity-v2)",
)
def test_capacity_v2_structure_and_bounds():
    import json

    report = json.loads(Path("reports/uci350-capacity-v2.json").read_text())
    assert report["partition"] == "test"
    assert report["cohort"] == "October 2005"
    assert report["customers"] == 6000
    assert report["events"] == 1327
    assert report["v1_model_id"] == "uci350-xgb-raw-v1"
    assert report["v2_model_id"] == "uci350-xgb-raw-v2"
    assert report["bootstrap_draws"] == 2000
    assert report["seed"] == 42
    assert report["tie_policy"] == "proportional credit among customers tied for the remaining slots"

    capacities = {s["capacity_percent"]: s for s in report["scenarios"]}
    assert set(capacities) == {5.0, 10.0, 20.0}
    for pct, scenario in capacities.items():
        slots = int(6000 * pct / 100)
        assert scenario["slots"] == slots
        assert 0.0 <= scenario["v1"]["event_capture"] <= 1.0
        assert 0.0 <= scenario["v2"]["event_capture"] <= 1.0
        d = scenario["v2_minus_v1"]
        assert -0.2 < d["mean_delta"] < 0.2
        assert d["lower_95"] <= d["mean_delta"] <= d["upper_95"]
