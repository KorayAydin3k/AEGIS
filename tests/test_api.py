import json
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from aegis.api import Account, EXAMPLE, MODEL_ID, ServingModel, load_serving_model
from aegis.split import FEATURES


@pytest.mark.parametrize("change", [
    {"LIMIT_BAL": 0}, {"LIMIT_BAL": "100000"}, {"PAY_0": True}, {"PAY_3": 10},
    {"PAY_AMT1": -1}, {"BILL_AMT2": 2**53}, {"SEX": 2}, {"default payment next month": 1},
])
def test_account_rejects_invalid_fields(change):
    with pytest.raises(ValidationError):
        Account.model_validate(EXAMPLE | change)


def test_account_requires_all_fields_in_contract_order():
    account = dict(reversed(list(EXAMPLE.items()))) | {"PAY_0": -2, "BILL_AMT4": -1000}
    assert set(Account.model_fields) == set(FEATURES)
    np.testing.assert_array_equal(Account.model_validate(account).row()[0], [account[k] for k in FEATURES])
    del account["PAY_AMT2"]
    with pytest.raises(ValidationError):
        Account.model_validate(account)


def test_equality_means_review():
    model = ServingModel(pipeline=None, cutoffs=tuple(np.linspace(.1, .6, 9)), metrics=None)
    assert model.assessment(.6).flagged_for_review
    assert not model.assessment(.599).flagged_for_review


def test_serving_model_reports_the_published_cohort():
    metrics = json.loads(Path("reports/uci350-holdout.json").read_text(encoding="utf-8"))
    model = load_serving_model()
    assert model.metrics.cohort == metrics["cohort"]
    assert model.metrics.model_id == MODEL_ID
    assert model.metrics.customers == metrics["customers"]
