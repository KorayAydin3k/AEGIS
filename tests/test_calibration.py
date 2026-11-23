import numpy as np
import pytest

from aegis.calibration import reliability


def test_boundaries_empty_bins_and_weighted_error():
    result = reliability(np.array([0, 1, 0, 1]), np.array([0., .1, .1, 1.]))
    bands = result["bands"]
    assert [b["customers"] for b in bands] == [1, 2, 0, 0, 0, 0, 0, 0, 0, 1]
    assert bands[1]["events"] == 1
    assert bands[2]["observed_fraction"] is None
    assert result["ece_10_fixed_bins"] == pytest.approx(.2)


@pytest.mark.parametrize("labels, scores", [([], []), ([0], [1.1]), ([2], [.1]), ([1], [np.nan]), ([1, 0], [.1])])
def test_invalid_inputs(labels, scores):
    with pytest.raises(ValueError):
        reliability(np.array(labels), np.array(scores))
