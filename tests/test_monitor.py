import json

import numpy as np
import pytest

from aegis.api import EXAMPLE
from aegis.monitor import compare_bins, feature_profile, read_accounts
from aegis.split import FEATURES


def test_identical_samples_and_bin_boundary():
    values = np.array([-1., 0., 1., 2.])
    result = compare_bins(values, values[::-1], np.array([0., 1.]))
    assert result["psi"] == 0.
    assert result["reference_counts"] == result["current_counts"] == [1, 1, 2]


def test_empty_bins_produce_expected_smoothed_psi():
    result = compare_bins(np.zeros(4), np.ones(4), np.array([.5]))
    assert result["psi"] == pytest.approx(1.6 * np.log(9.))
    assert result["reference_counts"] == [4, 0]
    assert result["current_counts"] == [0, 4]


def test_frozen_feature_bins_preserve_codes_ties_and_tail_counts():
    values = np.array([-2, 0, 2])
    cat = feature_profile("PAY_0", values, np.array([-2, 9]))
    assert len(cat["cutoffs"]) == 11
    assert cat["current_counts"][-1] == 1
    assert cat["current_outside_reference_range"] == 1
    amount = feature_profile("LIMIT_BAL", np.full(20, 4), np.array([3, 4, 100]))
    assert amount["cutoffs"] == [4]
    assert amount["current_counts"] == [1, 2]
    assert amount["current_outside_reference_range"] == 2


@pytest.mark.parametrize("content", ["", "{}", "{", json.dumps(EXAMPLE | {"target": 0})])
def test_invalid_incoming_batch(tmp_path, content):
    path = tmp_path / "accounts.jsonl"
    path.write_text(content)
    with pytest.raises(ValueError, match="account|Line"):
        read_accounts(path)


def test_unlabeled_batch_uses_serving_schema_and_feature_order(tmp_path):
    path = tmp_path / "accounts.jsonl"
    rows = [EXAMPLE, EXAMPLE | {"PAY_0": -2, "BILL_AMT1": -120}]
    path.write_text("\n".join(map(json.dumps, rows)))
    np.testing.assert_array_equal(read_accounts(path), [[r[k] for k in FEATURES] for r in rows])
