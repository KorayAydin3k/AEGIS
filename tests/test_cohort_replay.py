from datetime import date
import json
from pathlib import Path

import pytest

from aegis.cohort_replay import replay

EXAMPLE = Path("examples/synthetic-cohort")
CUTOFF = date(2025, 1, 31)


def test_complete_and_partial(tmp_path):
    metadata = EXAMPLE / "metadata.csv"
    accounts = EXAMPLE / "accounts.jsonl"
    cohort, = replay(metadata, accounts, CUTOFF, "Synthetic")["cohorts"]
    assert cohort["status"] == "complete" and cohort["metrics"]["captured"] == 1
    pending = tmp_path / "metadata.csv"
    pending.write_text(metadata.read_text().rsplit("2025-01-31", 1)[0] + "\n")
    with pytest.raises(ValueError, match="finalization"):
        replay(pending, accounts, CUTOFF, "Synthetic")
    rows = [json.loads(line) for line in accounts.read_text().splitlines()]
    rows[0]["event"] = None
    observations = tmp_path / "accounts.jsonl"
    observations.write_text("\n".join(map(json.dumps, rows)))
    cohort, = replay(pending, observations, CUTOFF, "Synthetic")["cohorts"]
    assert (cohort["matched_final_outcomes"], cohort["metrics"]) == (1, None)
    observations.write_text(json.dumps(rows[0]))
    with pytest.raises(ValueError, match="missing"):
        replay(pending, observations, CUTOFF, "Synthetic")


def test_replay_across_scoring_batches(monkeypatch):
    args = EXAMPLE / "metadata.csv", EXAMPLE / "accounts.jsonl", CUTOFF, "Synthetic"
    expected = replay(*args)
    monkeypatch.setattr("aegis.cohort_replay.BATCH_SIZE", 1)
    assert replay(*args) == expected


def test_timing_audit_repeated_accounts_and_pending_labels(tmp_path):
    metadata = tmp_path / "timing.csv"
    metadata.write_text((EXAMPLE / "metadata.csv").read_text() +
                        "b,2025-03-31,2025-03-31,2025-04,\n"
                        "b,2025-02-28,2025-02-28,2025-03,\n")
    original = (EXAMPLE / "accounts.jsonl").read_text()
    account = json.loads(original.splitlines()[0])
    data = tmp_path / "data.jsonl"
    data.write_text(original.rstrip() + "\n" + "\n".join(
        json.dumps(dict(account, score_date=day, event=None)) for day in ("2025-03-31", "2025-02-28")))
    report = replay(metadata, data, date(2025, 3, 31), "Demo", synthetic=True)
    audit = report["timing_audit"]
    assert audit["sample"] == "synthetic"
    assert audit["unique_accounts"] == 2
    assert audit["accounts_in_multiple_score_months"] == 1
    assert "account_key" not in json.dumps(report)
    assert [c["status"] for c in report["cohorts"]] == ["complete", "incomplete", "awaiting_horizon"]
    for cohort in report["cohorts"]:
        assert audit["outcome_months"][cohort["outcome_month"]] == {
            "accounts": cohort["predictions"], "final_labels": cohort["matched_final_outcomes"]}
