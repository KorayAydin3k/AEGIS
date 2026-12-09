"""Checks for the FSC Taiwan card market panel model (fsc-taiwan-panel-v1).

This is a market-level institution-month regression, not an account-level model.
It cannot be linked to the UCI account outcomes or used to evaluate the frozen
card model. Tests verify the report structure and bounds; regeneration requires
the bundled FSC reference file already in the repository.
"""
from pathlib import Path

import pytest


@pytest.mark.skipif(
    not Path("reports/fsc-taiwan-panel-v1.json").exists(),
    reason="panel report not generated locally (run make taiwan-panel)",
)
def test_panel_report_structure_and_bounds():
    import json

    report = json.loads(Path("reports/fsc-taiwan-panel-v1.json").read_text())
    assert report["model_id"] == "fsc-taiwan-panel-v1"
    assert report["source"] == "https://data.gov.tw/dataset/45209"
    assert report["license"] == "Open Government Data License, version 1.0"
    assert report["csv_sha256"] == "d4fb2450509de48073eb972cb3e0d070e31f7a85384bba84842b049f499009fd"
    assert report["first_observation_month"] == "2015-01"
    assert report["last_observation_month"] == "2026-09"
    assert report["observed_month_count"] == 141
    assert report["institutions_in_panel"] > 0
    assert report["train_rows"] > 0
    assert report["test_rows"] > 0
    m = report["metrics"]
    assert 0.0 < m["test_mae"] < 0.2
    assert 0.8 < m["test_r2"] < 1.0
    # Out-of-time test must beat a naive baseline that always predicts the train mean.
    assert m["test_mae"] < m["baseline_mae"]
    assert m["test_r2"] > m["baseline_r2"]
