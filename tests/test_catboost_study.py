"""Native category regression checks for the optional research experiment."""
import numpy as np
import pytest

pytest.importorskip("catboost")
from aegis.catboost_study import CATEGORIES, FEATURES, native_inputs


def test_native_codes_and_amounts():
    x = np.zeros((3, len(FEATURES)))
    x[:, CATEGORIES] = np.array([[-2], [0], [2]])
    x[:, FEATURES.index("BILL_AMT1")] = [-150, 0, 250]
    values = native_inputs(x)
    assert len(CATEGORIES) == 6
    for i in CATEGORIES:
        assert values[:, i].tolist() == ["-2", "0", "2"]
    assert values[:, FEATURES.index("BILL_AMT1")].tolist() == [-150, 0, 250]


def test_fractional_status_is_rejected():
    x = np.zeros((1, len(FEATURES)))
    x[0, CATEGORIES[0]] = 0.5
    with pytest.raises(ValueError, match="integer repayment codes"):
        native_inputs(x)
