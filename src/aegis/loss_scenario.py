"""Undiscounted expected loss under explicit, user-supplied research assumptions."""
import argparse
import json
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Path to a JSON scenario")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"), parse_float=Decimal)
        scenario = Scenario.model_validate(data)
    except (OSError, UnicodeError, json.JSONDecodeError, ValidationError) as exc:
        parser.exit(2, f"Invalid scenario: {exc}\n")
    print(json.dumps(calculate(scenario), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
