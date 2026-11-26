import numpy as np
import pytest

from aegis.segments import segment_summary, status_scores


def test_category_benchmark_uses_train_rates_and_falls_back_to_prior():
    scores = status_scores(np.array([0, 0, -2, 1]), np.array([1, 0, 0, 0]), np.array([-2, 0, 2]))
    np.testing.assert_allclose(scores, [0.125, 1.25 / 3, 0.25])


def test_capture_includes_equal_scores_and_interval_contains_estimate():
    report = segment_summary(np.array([1, 1, 0]), np.array([0.5, 0.4, 0.6]), 0.5)
    assert (report["flagged"], report["captured"], report["missed"]) == (2, 1, 1)
    assert report["capture_interval_95"][0] < report["capture"] < report["capture_interval_95"][1]


@pytest.mark.parametrize("labels", [[], [0, 0]])
def test_undefined_capture(labels):
    result = segment_summary(np.array(labels), np.zeros(len(labels)), 0.5)
    assert result["capture"] is result["capture_interval_95"] is None


def test_identical_rankings_have_zero_paired_capture_difference(monkeypatch):
    from aegis import segments
    monkeypatch.setattr(segments, "DRAWS", 20)
    labels = np.array([0, 1] * 10)
    reference = np.array([0.1, 0.1, 0.7, 0.9] * 5)
    assert segments.capture_difference(labels, reference, reference * 0.5) == {
        "delta": 0.0, "lower_95": 0.0, "upper_95": 0.0,
    }
