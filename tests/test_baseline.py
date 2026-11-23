import numpy as np
import pytest

from aegis.audit import TARGET
from aegis.baseline import development_data, model_pipeline, read_partitions, summarize
from aegis.split import FEATURES


def test_test_partition_requires_only_id_and_inputs_follow_allowlist():
    training = dict.fromkeys(FEATURES, 3) | {"ID": 1, TARGET: 1, "SEX": 999}
    validation = training | {"ID": 2, TARGET: 0}
    groups = development_data([training, validation, {"ID": 3}], {1: "train", 2: "validation", 3: "test"})
    assert groups["train"][0].tolist() == [[3] * len(FEATURES)]
    assert groups["validation"][1].tolist() == [0]


def test_tampered_manifest():
    with pytest.raises(ValueError, match="manifest"):
        read_partitions(b"edited", {"manifest_sha256": "wrong"})


def test_tied_review_cutoff():
    y = np.array([1, 1] + [0] * 18)
    assert summarize(y, np.full(20, 0.25))["capture_at_10pct_capacity"] == 0.1
    p = np.array([0.9, 0.8, 0.8] + [0.1] * 17)
    assert summarize(y, p)["capture_at_10pct_capacity"] == 0.75


def test_unseen_payment_code_can_be_scored():
    x = np.array([[i % 2] * len(FEATURES) for i in range(12)])
    pipeline = model_pipeline().fit(x, x[:, 0])
    sample = x[:1].copy()
    sample[0, FEATURES.index("PAY_0")] = 7
    p = pipeline.predict_proba(sample)
    assert 0 < p[0, 1] < 1
