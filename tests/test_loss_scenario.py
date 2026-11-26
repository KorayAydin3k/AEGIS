import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from aegis.loss_scenario import Scenario, calculate


@pytest.fixture
def data():
    return json.loads(Path("examples/loss-scenario.json").read_text())


def test_example_reconciles_account_and_portfolio_losses(data):
    report = calculate(Scenario.model_validate(data))
    assert [row["expected_loss"] for row in report["accounts"]] == ["700", "2000"]
    assert report["total_expected_loss"] == "2700"
    assert report["total_ead"] == "150000.00"


def test_subcent_losses_survive_aggregation(data):
    for row in data["accounts"]:
        row.update(pd="0.5", lgd="1", ead="0.01")
    assert Decimal(calculate(Scenario.model_validate(data))["total_expected_loss"]) == Decimal("0.01")


@pytest.mark.parametrize(("field", "value"), [("pd", 2), ("lgd", "-0.1"), ("ead", -1),
                                             ("pd", "NaN"), ("ead", "1.001"), ("lgd", True)])
def test_invalid_assumptions(data, field, value):
    data["accounts"][0][field] = value
    with pytest.raises(ValidationError):
        Scenario.model_validate(data)


def test_rejects_duplicate_accounts(data):
    data["accounts"].append(data["accounts"][0])
    with pytest.raises(ValidationError, match="once"):
        Scenario.model_validate(data)


@pytest.mark.parametrize(("field", "value"), [("currency", "USD"), ("horizon_months", 12),
                                             ("accounts", []), ("default_event", "  "),
                                             ("horizon_months", True), ("as_of", 0)])
def test_mismatched_contract(data, field, value):
    data[field] = value
    with pytest.raises(ValidationError):
        Scenario.model_validate(data)
