import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from aegis.threshold_stability import analyze


def test_stability_includes_ties_and_preserves_empty_capture():
    scores = np.array([.5] * 10)
    result = analyze(scores, np.zeros(10), np.arange(10), .5, draws=20)
    assert result["cutoff_percentiles"] == [.5] * 3
    group = result["groups"]["all"]
    assert group["reviewed_percentiles"] == [10] * 3
    assert group["shifts"][2]["capture"] is None
    assert group["shifts"][3]["changed"] == 10


def test_wrong_cutoff_rejected():
    with pytest.raises(ValueError, match="Frozen threshold"):
        analyze(np.array([.5] * 10), np.zeros(10), np.arange(10), .51)


def test_groups_reconcile_to_policy_and_capacity():
    reports = Path("reports")
    data = json.loads((reports / "uci350-threshold-stability.json").read_bytes())
    for key, file in (("policy", "operating-point"), ("capacity", "capacity")):
        raw = (reports / f"uci350-{file}.json").read_bytes()
        assert data[key + "_sha256"] == hashlib.sha256(raw).hexdigest()
    policy = json.loads((reports / "uci350-operating-point.json").read_bytes())
    groups = data["groups"]
    for i, row in enumerate(groups["all"]["shifts"]):
        for key in ("reviewed", "captured", "changed"):
            assert row[key] == sum(groups[g]["shifts"][i][key] for g in ("below_2", "at_least_2"))
        assert row["changed"] == abs(row["reviewed"] - policy["results"]["reviewed"])
    assert groups["all"]["shifts"][2]["captured"] == policy["results"]["true_positive"]
