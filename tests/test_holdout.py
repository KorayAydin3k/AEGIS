from pathlib import Path

import numpy as np
import pytest

from aegis import holdout
from aegis.audit import TARGET
from aegis.baseline import partition_data, summarize
from aegis.split import FEATURES


def test_holdout_extractor_skips_development_labels_and_features():
    example = dict.fromkeys(FEATURES, 8) | {"ID": 12, TARGET: 1}
    groups = partition_data([{"ID": 10}, example, {"ID": 11}],
                            {10: "train", 11: "validation", 12: "test"}, ("test",))
    assert list(groups) == ["test"]
    x, y = groups["test"]
    assert x.tolist() == [[8] * len(FEATURES)]
    assert y.tolist() == [1]


def test_policy_matches_committed_file_and_detects_edits():
    contents = Path("reports/uci350-operating-point.json").read_bytes()
    policy = holdout.read_policy(contents)
    assert policy["cutoffs_low_to_high"][-1] == policy["results"]["threshold"]
    with pytest.raises(ValueError, match="policy"):
        holdout.read_policy(contents.replace(b"0.10", b"0.11") + b" ")


def test_holdout_summary_omits_dynamic_review_capacity():
    y = np.array([0, 1])
    p = np.array([.2, .8])
    assert "capture_at_10pct_capacity" not in summarize(y, p, include_capacity=False)
    assert "capture_at_10pct_capacity" in summarize(y, p)


def test_bootstrap_keeps_predictions_and_threshold_fixed(monkeypatch):
    monkeypatch.setattr(holdout, "DRAWS", 20)
    result = holdout.sampling_intervals(np.array([0, 1, 0, 1]), np.array([.2, .8, .2, .8]), .9)
    for name, expected in (("roc_auc", 1.), ("brier_score", .04), ("recall", 0.)):
        assert list(result[name].values()) == pytest.approx([expected, expected])


def test_release_report_mismatch_preserves_published_bytes(tmp_path):
    from pathlib import Path
    from aegis.holdout import verify_report
    published = Path("reports/uci350-holdout.json").read_bytes()
    path = tmp_path / "published.json"
    path.write_bytes(published)
    with pytest.raises(ValueError, match="Recomputed"):
        verify_report(path, b"{}")
    assert path.read_bytes() == published
    path.write_bytes(b"{}")
    with pytest.raises(ValueError, match="fingerprint"):
        verify_report(path, b"{}")
