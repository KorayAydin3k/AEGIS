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


def test_stress_pairs_by_id_and_reconciles_even_if_order_changes(data):
    from aegis.loss_scenario import compare
    stress = json.loads(Path("examples/loss-stress.json").read_text())
    stress["accounts"].reverse()
    result = compare(Scenario.model_validate(data), Scenario.model_validate(stress))
    assert [r["change"] for r in result["accounts"]] == ["500", "1960"]
    assert result["stress"]["total_expected_loss"] == "5160"
    assert Decimal(result["total_change"]) == sum(Decimal(r["change"]) for r in result["accounts"])


@pytest.mark.parametrize("field", ["default_event", "as_of", "accounts", "scenario_id"])
def test_stress_requires_comparable_contracts(data, field):
    from aegis.loss_scenario import compare
    base = Scenario.model_validate(data)
    data["scenario_id"] += "-stress"
    data[field] = {"as_of": "2025-02-28", "accounts": data["accounts"][:1],
                   "default_event": "Different event", "scenario_id": base.scenario_id}[field]
    with pytest.raises(ValueError):
        compare(base, Scenario.model_validate(data))


def test_decrease_from_stress_is_reported_with_its_sign(data):
    from aegis.loss_scenario import compare
    base = Scenario.model_validate(data)
    data["scenario_id"] += "-alternative"
    for row in data["accounts"]:
        row["pd"] = "0"
    result = compare(base, Scenario.model_validate(data))
    assert result["total_change"] == "-2700"
