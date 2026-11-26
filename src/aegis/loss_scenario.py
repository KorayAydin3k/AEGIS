"""Undiscounted expected loss under explicit, user-supplied research assumptions."""
import argparse
import json
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Rate = Annotated[Decimal, Field(ge=0, le=1, decimal_places=8, allow_inf_nan=False)]
Amount = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2, allow_inf_nan=False)]


class Assumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: Label
    pd: Rate
    lgd: Rate
    ead: Amount


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: Label
    as_of: date
    currency: Literal["TWD"]
    horizon_months: Literal[1]
    default_event: Label
    assumption_source: Label
    accounts: Annotated[list[Assumptions], Field(min_length=1, max_length=6000)]

    @field_validator("horizon_months", mode="before")
    @classmethod
    def integer_month(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("horizon_months requires an integer")
        return value

    @field_validator("as_of", mode="before")
    @classmethod
    def calendar_date(cls, value: object) -> date:
        if isinstance(value, str):
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        if type(value) is date:
            return value
        raise ValueError("as_of requires a YYYY-MM-DD date")

    @model_validator(mode="after")
    def unique_accounts(self) -> Self:
        if len({a.account_id for a in self.accounts}) != len(self.accounts):
            raise ValueError("Each account must appear once per scenario")
        return self


def calculate(scenario: Scenario) -> dict:
    # Bounds allow 18 exposure digits, two rates with eight places, and 6,000 rows.
    with localcontext() as ctx:
        ctx.prec = 48
        total = Decimal(0)
        exposure = Decimal(0)
        rows = []
        for account in scenario.accounts:
            pd = account.pd.quantize(Decimal("0.00000001"))
            lgd = account.lgd.quantize(Decimal("0.00000001"))
            ead = account.ead.quantize(Decimal("0.01"))
            loss = pd * lgd * ead
            rows.append({"account_id": account.account_id, "pd": str(pd), "lgd": str(lgd),
                         "ead": str(ead), "expected_loss": format(loss.normalize(), "f")})
            total += loss
            exposure += ead
        return {**scenario.model_dump(mode="json", exclude={"accounts"}),
                "basis": "hypothetical undiscounted single-scenario expected loss",
                "accounts": rows, "total_ead": format(exposure, "f"),
                "total_expected_loss": format(total.normalize(), "f")}


def compare(base: Scenario, stress: Scenario) -> dict:
    """Compare conditional losses for matched accounts under two explicit scenarios."""
    for field in ("as_of", "currency", "horizon_months", "default_event"):
        if getattr(base, field) != getattr(stress, field):
            raise ValueError(f"Scenarios differ on {field}")
    if base.scenario_id == stress.scenario_id:
        raise ValueError("Base and stress scenario IDs must be distinct")
    before = calculate(base)
    after = calculate(stress)
    stress_rows = {r["account_id"]: r for r in after["accounts"]}
    if set(stress_rows) != {r["account_id"] for r in before["accounts"]}:
        raise ValueError("Scenarios must contain the same set of account IDs")
    rows = []
    with localcontext() as ctx:
        ctx.prec = 48
        for left in before["accounts"]:
            key = left["account_id"]
            right = stress_rows[key]
            change = Decimal(right["expected_loss"]) - Decimal(left["expected_loss"])
            rows.append({"account_id": key, "base_expected_loss": left["expected_loss"],
                         "stress_expected_loss": right["expected_loss"], "change": format(change, "f")})
        total_change = Decimal(after["total_expected_loss"]) - Decimal(before["total_expected_loss"])
    return {"basis": "hypothetical undiscounted one-month stress comparison",
            "as_of": base.as_of.isoformat(), "currency": base.currency, "horizon_months": base.horizon_months,
            "default_event": base.default_event, "accounts": rows,
            "base": {k: before[k] for k in ("scenario_id", "assumption_source", "total_ead", "total_expected_loss")},
            "stress": {k: after[k] for k in ("scenario_id", "assumption_source", "total_ead", "total_expected_loss")},
            "total_change": format(total_change, "f")}


def read_scenario(path: Path) -> Scenario:
    data = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    return Scenario.model_validate(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Path to a JSON scenario")
    parser.add_argument("--stress", type=Path, help="Compare a second scenario on the same accounts")
    args = parser.parse_args()
    try:
        scenario = read_scenario(args.input)
        report = compare(scenario, read_scenario(args.stress)) if args.stress else calculate(scenario)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Invalid scenario: {exc}\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
