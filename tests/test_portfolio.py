import numpy as np
import pytest

from aegis.portfolio import summarize_portfolio


def test_portfolio_aggregates_full_precision_at_frozen_boundaries():
    cutoffs = tuple(float(i / 10) for i in range(1, 10))
    summary = summarize_portfolio(np.array([0., .1, .9, 1.]), cutoffs, "example")
    assert summary.accounts == 4
    assert summary.expected_default_count == 2.
    assert summary.mean_default_probability == .5
    assert summary.flagged_accounts == 2
    assert summary.flagged_share == .5
    assert summary.bands[0].accounts == summary.bands[1].accounts == 1
    assert summary.bands[-1].mean_default_probability == pytest.approx(.95)
    assert summary.bands[2].mean_default_probability is None
    assert sum(b.accounts for b in summary.bands) == 4
    assert sum(b.share for b in summary.bands) == 1.


@pytest.mark.parametrize("bad", [[], [.3, float("nan")], [1.2]])
def test_invalid_scores_fail(bad):
    with pytest.raises(ValueError):
        summarize_portfolio(np.array(bad), tuple(np.arange(1, 10) / 10), "example")
