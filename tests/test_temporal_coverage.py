from datetime import date
import json
from pathlib import Path

import pytest

from aegis.temporal_coverage import coverage

EXAMPLE = Path("examples/synthetic-cohort")
CLOSE = date(2025, 1, 31)


def test_example_is_only_a_timing_check():
    result = coverage(EXAMPLE / "metadata.csv", EXAMPLE / "controls.json", CLOSE)
    assert result["counts_and_timing_complete"] and result["sample"] == "synthetic"
    assert result["monthly"][0]["final_labels"] == 2
    assert "metrics" not in result


def test_missing_month_pending_incomplete_and_repeated_account(tmp_path):
    manifest = tmp_path / "timing.csv"
    controls = tmp_path / "control.json"
    manifest.write_text((EXAMPLE / "metadata.csv").read_text().splitlines()[0] +
                        "\nprivate-id,2024-10-31,2024-10-31,2024-11,2024-11-30\n"
                        "private-id,2024-12-31,2024-12-31,2025-01,\n"
                        "private-id,2025-01-31,2025-01-31,2025-02,\n")
    controls.write_text(json.dumps(dict(sample="unverified", source_release="fixture",
        first_outcome="2024-11", last_outcome="2025-02",
        expected_accounts={"2024-11": 2, "2024-12": 1, "2025-01": 1, "2025-02": 1})))
    report = coverage(manifest, controls, CLOSE)
    assert not report["counts_and_timing_complete"]
    assert [m["status"] for m in report["monthly"]] == [
        "count_mismatch", "missing_month", "incomplete", "pending"]
    assert report["monthly"][1]["finalized_share"] is None
    assert report["accounts_in_multiple_score_months"] == 1
    assert "private-id" not in json.dumps(report)


@pytest.mark.parametrize("change", [
    {"expected_accounts": {"2025-01": True}}, {"sample": "verified"},
    {"first_outcome": "2024-12"}, {"first_outcome": "2005-10"},
    {"last_outcome": "2025-03"}, {"source_release": ""},
    {"first_outcome": "2024-12", "last_outcome": "2024-12", "expected_accounts": {"2024-12": 1}},
])
def test_invalid_controls(tmp_path, change):
    controls = tmp_path / "control.json"
    controls.write_text(json.dumps(json.loads((EXAMPLE / "controls.json").read_text()) | change))
    with pytest.raises(ValueError):
        coverage(EXAMPLE / "metadata.csv", controls, CLOSE)


def test_duplicate_control_month(tmp_path):
    path = tmp_path / "control.json"
    path.write_text((EXAMPLE / "controls.json").read_text().replace(
        '"2025-01": 2', '"2025-01": 1, "2025-01": 2'))
    with pytest.raises(ValueError, match="Duplicate"):
        coverage(EXAMPLE / "metadata.csv", path, CLOSE)
