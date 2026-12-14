import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from aegis.group_ablation import FEATURES, GROUPS, allocation


def test_fractional_budget():
    np.testing.assert_allclose(allocation([.8, .7, .7, .2], 2), [1, .5, .5, 0])
    np.testing.assert_allclose(allocation([.1] * 4, 1), [.25] * 4)
    for scores, budget in (([np.nan], 1), ([.2], 0), ([.3], 2), ([1.1], 1)):
        with pytest.raises(ValueError):
            allocation(scores, budget)


def test_group_ablation_evidence():
    r = json.loads(Path("reports/uci350-group-ablation.json").read_bytes())
    raw = Path("reports/uci350-comparison.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == r["comparison_sha256"]
    assert r["partition"] == "validation" and r["slots"] * 10 == r["customers"] == 6000
    assert sorted(sum(GROUPS.values(), [])) == sorted(FEATURES)
    assert set(r["experiments"]) == set(GROUPS)
    for name, v in r["experiments"].items():
        assert v["excluded"] == GROUPS[name]
        assert v["inputs"] == [f for f in FEATURES if f not in GROUPS[name]]
        change = v["expected_captured"] - r["expected_captured"]
        assert abs(change) <= v["displaced_slot_mass"] + 1e-8 <= r["slots"] + 1e-8
        assert v["capture_change"]["delta"] == pytest.approx(change / r["events"])
        assert v["log_loss_change"]["mean_delta"] == pytest.approx(
            v["metrics"]["log_loss"] - r["reference"]["log_loss"], abs=1e-8)
        for key in ("log_loss_change", "capture_change"):
            assert v[key]["lower_95"] <= v[key]["upper_95"]
