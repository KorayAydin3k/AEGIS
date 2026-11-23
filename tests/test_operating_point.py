import numpy as np
import pytest

from aegis.operating_point import evaluate_bands, validation_edges


def test_ties_enter_higher_band_and_expand_review():
    scores = np.array([.1] * 16 + [.9] * 4)
    y = np.array([0, 1] * 10)
    edges = validation_edges(scores)
    result = evaluate_bands(y, scores, edges)
    assert result["threshold"] == .9
    assert result["at_threshold"] == result["reviewed"] == 4
    assert result["review_fraction"] == .2
    assert [result[k] for k in ("true_positive", "false_positive", "true_negative", "false_negative")] == [2, 2, 8, 8]
    assert result["bands"][0]["observed_fraction"] is None
    assert sum(b["customers"] for b in result["bands"]) == 20
    assert sum(b["events"] for b in result["bands"]) == 10
    assert result["ks"] == pytest.approx(0)
    assert result["gini"] == pytest.approx(0)


def test_frozen_threshold_on_different_scores():
    edges = validation_edges(np.arange(20) / 20)
    y = np.array([0, 1])
    result = evaluate_bands(y, np.array([.11, .12]), edges)
    assert result["reviewed"] == 0
    assert result["precision"] is None
    assert result["recall"] == result["f1"] == 0
    assert result["gini"] == result["ks"] == 1


@pytest.mark.parametrize("scores", [np.ones(9), np.ones((10, 1)), np.full(10, np.nan), np.full(10, 1.1)])
def test_invalid_validation_scores(scores):
    with pytest.raises(ValueError):
        validation_edges(scores)
