import numpy as np
import pytest

from aegis.availability import EXCLUSIONS
from aegis.baseline import feature_transform
from aegis.split import FEATURES


@pytest.mark.parametrize("excluded", EXCLUSIONS.values())
def test_reduced_schema_encodes_only_retained_status_fields(excluded):
    fields = tuple(f for f in FEATURES if f not in excluded)
    data = np.array([[0] * len(fields), [1] * len(fields)])
    transform = feature_transform(fields).fit(data)
    status = [i for i, f in enumerate(fields) if f.startswith("PAY_") and "AMT" not in f]
    assert transform.transformers_[0][2] == status
    assert transform.transformers_[1][2] == [i for i in range(len(fields)) if i not in status]
    assert len(fields) + len(excluded) == 19
