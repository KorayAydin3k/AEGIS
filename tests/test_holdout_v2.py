"""Checks for the v2 holdout evaluation (train on train + validation, evaluate on frozen test).

v2 is a candidate evaluation only: v1 artefacts and reports are left untouched. These tests do
not retrain the model (that requires the UCI download); they verify the v2 report structure and
that the v1 release fingerprint is preserved.
"""
from pathlib import Path

import numpy as np
import pytest

from aegis import holdout_v2


def test_sampling_intervals_keeps_predictions_and_threshold_fixed(monkeypatch):
    monkeypatch.setattr(holdout_v2, "DRAWS", 20)
    result = holdout_v2.sampling_intervals(
        np.array([0, 1, 0, 1]), np.array([.2, .8, .2, .8]), .9)
    for name, expected in (("roc_auc", 1.), ("brier_score", .04), ("recall", 0.)):
        assert list(result[name].values()) == pytest.approx([expected, expected])


def test_v1_holdout_fingerprint_preserved():
    """v1 release report must remain byte-identical to its pinned SHA-256."""
    from aegis import holdout
    published = Path("reports/uci350-holdout.json").read_bytes()
    holdout.verify_report(Path("reports/uci350-holdout.json"), published)


@pytest.mark.skipif(not Path("reports/uci350-holdout-v2.json").exists(),
                    reason="v2 report not generated locally (run make holdout-v2)")
def test_v2_report_structure_and_bounds():
    import json
    report = json.loads(Path("reports/uci350-holdout-v2.json").read_text())
    assert report["model"] == holdout_v2.MODEL_ID
    assert report["partition"] == "test"
    assert report["customers"] == 6000
    assert report["events"] == 1327
    assert report["policy_sha256"] == holdout_v2.POLICY_SHA256
    m = report["metrics"]
    assert 0.7 < m["roc_auc"] < 0.9
    assert 0.3 < m["log_loss"] < 0.6
    # Threshold carried forward unchanged from v1; test data never influences it.
    assert report["review"]["threshold"] == holdout_v2.V1_THRESHOLD
    assert report["review"]["threshold"] == 0.5697740316390991
