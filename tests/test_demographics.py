import numpy as np
import pytest

from aegis.demographics import audit_groups, evaluate


@pytest.mark.parametrize(("age", "band"), [(29, "under 30"), (30, "30-39"), (39, "30-39"),
                                          (40, "40-49"), (50, "50+")])
def test_age_boundaries_and_undocumented_education(age, band):
    fields = audit_groups({"AGE": age, "EDUCATION": 0, "SEX": 2})
    assert fields == {"age": band, "education": "undocumented codes", "recorded_sex": "female"}


def test_denominators_and_inclusive_cutoff():
    m = evaluate(np.array([1, 1, 0]), np.array([0.1, 0.5, 0.6]), 0.5, 10)
    assert m["selection"]["rate"] == 2/3
    assert m["share_of_queue"]["rate"] == 0.2
    assert m["false_negative"]["rate"] == 0.5
    assert m["false_positive"]["rate"] == 1


def test_single_class_zero_queue():
    m = evaluate(np.array([0]), np.array([0.1]), 0.5, 0)
    assert m["roc_auc"] is m["false_negative"]["rate"] is m["share_of_queue"]["wilson_95"] is None
