import numpy as np
import pytest

from aegis.comparison import challenger, paired_loss
from aegis.split import FEATURES


def test_paired_identical_predictions_have_zero_width():
    y = np.array([0, 1, 0, 1])
    p = np.full(4, 0.5)
    assert set(paired_loss(y, p, p).values()) == {0.0}


def test_paired_improvement_has_negative_sign():
    y = np.array([0, 1, 0, 1])
    result = paired_loss(y, np.full(4, .5), np.where(y, .75, .25))
    assert result["mean_delta"] == pytest.approx(np.log(.5 / .75))
    assert result["upper_95"] < 0


def test_tree_transform_keeps_explicit_zero_and_handles_unseen_codes():
    x = np.zeros((40, len(FEATURES)))
    y = np.arange(40) % 2
    x[:, FEATURES.index("PAY_0")] = y
    pipe = challenger().set_params(tree__n_estimators=2).fit(x, y)
    x[:1, FEATURES.index("PAY_0")] = 7
    matrix = pipe.named_steps["features"].transform(x[:1])
    assert isinstance(matrix, np.ndarray) and (matrix == 0).any()
    assert np.isfinite(pipe.predict_proba(x[:1])).all()
