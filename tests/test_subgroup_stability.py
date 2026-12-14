import hashlib
import json
from pathlib import Path

import numpy as np

from aegis.subgroup_stability import describe


def test_undefined_rates_stay_missing():
    group = describe(np.zeros(2), np.array([[0., 0.], [.5, 0.]]))
    assert group["original_capture"] is group["capture"] is group["exit_share"] is None
    assert group["entries"] == [.5] * 3


def test_queue_turnover_with_unchanged_group_size():
    group = describe(np.array([1, 0]), np.array([[1., 0.], [.5, .5]]))
    assert group["slots"] == [1.] * 3
    assert group["exits"] == group["entries"] == group["capture"] == [.5] * 3


def test_subgroup_evidence():
    root = Path("reports")
    r = json.loads((root / "uci350-subgroup-stability.json").read_bytes())
    for name, key in (("refit-stability", "refit_sha256"), ("demographics", "demographics_sha256")):
        assert hashlib.sha256((root / f"uci350-{name}.json").read_bytes()).hexdigest() == r[key]
    assert r["partition"] == "validation" and r["refits"] == 100
    assert set(r["groups"]) == {"recorded_sex", "age", "education", "repayment"}
    for groups in r["groups"].values():
        for key, expected in (("accounts", 6000), ("events", 1327), ("original_slots", 600), ("original_caught", 429)):
            assert sum(g[key] for g in groups.values()) == expected
        for g in groups.values():
            for key in ("selection", "capture", "exit_share"):
                if g[key] is not None:
                    a, b, c = g[key]
                    assert 0 <= a <= b <= c <= 1
            assert g["exits"][2] <= g["original_slots"]
