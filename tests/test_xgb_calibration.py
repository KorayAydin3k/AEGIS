from io import BytesIO

import joblib
import numpy as np
import pytest
import xgboost
from scipy.special import expit

from aegis.split import FEATURES
from aegis.xgb_calibration import fit_candidates, frozen_parameters


def test_sigmoid_uses_raw_margin_and_serializes():
    rng = np.random.default_rng(54)
    x = rng.integers(0, 4, size=(150, len(FEATURES)))
    y = (x[:, 0] + rng.normal(size=150) > 1.5).astype(int)
    models = fit_candidates(x, y, {"tree__max_depth": 3, "tree__n_estimators": 5})
    raw = models["raw"]
    margin = raw.decision_function(x)
    np.testing.assert_allclose(expit(margin), raw.predict_proba(x)[:, 1], atol=1e-7)
    sigmoid = models["sigmoid"]
    mapping = sigmoid.calibrated_classifiers_[0].calibrators[0]
    np.testing.assert_allclose(mapping.predict(margin), sigmoid.predict_proba(x)[:, 1])
    for model in models.values():
        stream = BytesIO()
        joblib.dump(model, stream)
        stream.seek(0)
        np.testing.assert_array_equal(joblib.load(stream).predict_proba(x), model.predict_proba(x))


@pytest.mark.parametrize(("key", "value"), [
    ("manifest_sha256", "different"), ("validation_selection", "logistic"),
    ("feature_order", []), ("chosen_parameters", {"tree__max_depth": 99}),
])
def test_mismatched_comparison_is_rejected(key, value):
    contract = {"source_archive_sha256": "data", "manifest_sha256": "split"}
    params = {"tree__max_depth": 3, "tree__n_estimators": 220}
    comparison = dict(contract, validation_selection="xgboost", feature_order=list(FEATURES),
                      xgboost_version=xgboost.__version__, chosen_parameters=params)
    assert frozen_parameters(comparison, contract) == params
    with pytest.raises(ValueError):
        frozen_parameters({**comparison, key: value}, contract)
