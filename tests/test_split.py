from collections import Counter

import pytest

from aegis.audit import TARGET
from aegis.split import FEATURES, assign


def sample():
    return [{"ID": i + 1, TARGET: i % 2} for i in range(100)]


def test_complete_disjoint_stratified_assignment():
    rows = sample()
    result = assign(rows)
    assert set(result) == {r["ID"] for r in rows}
    counts = Counter(result.values())
    for event in (0, 1):
        assert counts["train", event] == 30
        assert counts["validation", event] == counts["test", event] == 10
    assert assign(reversed(rows)) == result
    assert assign(rows, seed=43) != result


@pytest.mark.parametrize("extra", [
    {"ID": 1, TARGET: 1}, {"ID": 1.5, TARGET: 1}, {"ID": 101, TARGET: 2},
])
def test_rejects_invalid_identity_or_label(extra):
    with pytest.raises(ValueError):
        assign([*sample(), extra])


def test_rejects_single_class():
    with pytest.raises(ValueError):
        assign([{"ID": 1, TARGET: 0}])


def test_feature_contract():
    assert len(set(FEATURES)) == len(FEATURES) == 19
    assert set(FEATURES).isdisjoint({"ID", TARGET, "AGE", "EDUCATION", "MARRIAGE", "SEX"})
