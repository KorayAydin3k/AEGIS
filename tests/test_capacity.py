import numpy as np
import pytest

from aegis.capacity import queue_metrics


def test_random_ties_receive_proportional_slots():
    y = np.array([1, 0, 1, 1, 0])
    scores = np.array([0.9, 0.7, 0.7, 0.7, 0.2])
    result = queue_metrics(y, scores, 2)
    assert result["expected_events_reviewed"] == pytest.approx(1 + 2/3)
    assert result["expected_queue_precision"] == pytest.approx((1 + 2/3) / 2)
    assert result["expected_events_outside"] == pytest.approx(4/3)
    assert queue_metrics(y, scores, 5)["event_capture"] == 1


@pytest.mark.parametrize("slots", [0, 3])
def test_invalid_capacity(slots):
    with pytest.raises(ValueError, match="Review slots"):
        queue_metrics(np.array([0, 1]), np.array([0.1, 0.9]), slots)
