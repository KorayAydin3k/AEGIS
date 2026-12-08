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


def test_replay_records_the_supplied_cohort():
    args = EXAMPLE / "metadata.csv", EXAMPLE / "accounts.jsonl", CUTOFF, "fsc-taiwan-2005"
    cohort, = replay(*args)["cohorts"]
    assert cohort["cohort_id"] == "fsc-taiwan-2005"
    assert cohort["status"] == "complete" and cohort["metrics"]["captured"] == 1
