"""Early warning rules A, B and C as defined in docs/early-warning.md. Synthetic data only: no input path exists."""
import argparse
import hashlib
import json
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
# Read-only, so that no caller can change a rule, the threshold or the test months.
PLAN = json.loads((ROOT / "benchmarks/early_warning_plan.json").read_bytes(), object_hook=lambda item: MappingProxyType(
    {key: tuple(value) if isinstance(value, list) else value for key, value in item.items()}))
OUTCOME_MONTHS = PLAN["outcome_months"]
SYNTHETIC_OUTCOME_MONTHS = tuple(f"2001-{number:02}" for number in range(7, 13))
RULES = ("A", "B", "C")


class Loan(NamedTuple):
    balance: Decimal | None
    days: Decimal | None
    charged: Decimal | None

    @property
    def active(self):
        return self.balance is not None and self.balance > 0


def shift(month, step):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("Invalid month")
    count = int(month[:4]) * 12 + int(month[5:]) - 1 + step
    return f"{count // 12:04}-{count % 12 + 1:02}"


def group(days):
    if days is None:
        return "not_reported"
    if not isinstance(days, Decimal) or not days.is_finite() or days < 0 or days != int(days):
        raise ValueError("Invalid delinquency")
    return next(name for name, limits in PLAN["delinquency_groups"].items()
                if limits and days >= limits[0] and (limits[1] is None or days <= limits[1]))


def record(fraction):
    """Percent with the planned number of decimals, ties away from zero."""
    scaled = abs(fraction) * 100 * 10 ** PLAN["recorded_decimals"]
    units = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    return Decimal(-units if fraction < 0 else units).scaleb(-PLAN["recorded_decimals"])


def select(months, names):
    """The needed months only. Any other month is ignored, a later one included."""
    chosen = {}
    for name in names:
        if name not in months:
            raise ValueError(f"The rule needs {name}")
        chosen[name] = months[name]
    if len({frozenset(loans) for loans in chosen.values()}) > 1:
        raise ValueError("The months do not hold the same loans")
    for loans in chosen.values():
        for loan in loans.values():
            if any(value is not None and not (isinstance(value, Decimal) and value.is_finite())
                   for value in (loan.balance, loan.charged)):
                raise ValueError("Invalid amount")
    return chosen


def balances(loans):
    """Active balance by delinquency group."""
    cells = {}
    for loan in loans.values():
        if loan.active:
            name = group(loan.days)
            cells[name] = cells.get(name, 0) + Fraction(loan.balance)
    if not cells:
        raise ValueError("A month has no active balance")
    return cells


def rates(start, outcome):
    """Loss rates of one period, overall and by the delinquency group at its start.

    An unreported amount adds nothing here. It is not an observed zero, and unreported() discloses it.
    """
    base = balances(start)
    losses = dict.fromkeys(base, Fraction(0))
    for key, loan in start.items():
        if loan.active:
            losses[group(loan.days)] += Fraction(outcome[key].charged or 0)
    return sum(losses.values()) / sum(base.values()), {name: losses[name] / base[name] for name in base}


def unreported(start, outcome):
    """Share of the active balance without a stated loss, worded so that no small number of loans shows."""
    active = {key: Fraction(loan.balance) for key, loan in start.items() if loan.active}
    absent = [balance for key, balance in active.items() if outcome[key].charged is None]
    if not absent:
        return "none"
    if len(absent) < PLAN["minimum_loans"]:
        return f"below {PLAN['minimum_loans']} loans"
    return f"{float(100 * sum(absent) / sum(active.values())):.1f}% of balance"


def mean(values):
    return sum(values) / len(values)


def forecast(months, anchor):
    horizon, periods = PLAN["horizon_months"], PLAN["history_periods"]
    starts = [shift(anchor, step - horizon) for step in range(1 - periods, 1)]
    pairs = [(start, shift(start, horizon)) for start in starts]
    chosen = select(months, sorted({anchor, *starts, *(end for _, end in pairs)}))
    history = [rates(chosen[start], chosen[end]) for start, end in pairs]
    average = mean([overall for overall, _ in history])
    today = balances(chosen[anchor])
    expected, without = Fraction(0), []
    for name in PLAN["delinquency_groups"]:
        if name in today:
            known = [groups[name] for _, groups in history if name in groups]
            if not known:
                without.append(name)
            expected += today[name] * (mean(known) if known else average)
    return dict(anchor_month=anchor, outcome_month=shift(anchor, horizon), A=record(history[-1][0]),
                B=record(average), C=record(expected / sum(today.values())), groups_without_history=without,
                history_amounts_not_reported={end: unreported(chosen[start], chosen[end]) for start, end in pairs})


def actual(months, anchor):
    outcome = shift(anchor, PLAN["horizon_months"])
    chosen = select(months, [anchor, outcome])
    overall, _ = rates(chosen[anchor], chosen[outcome])
    return dict(outcome_month=outcome, rate=record(overall),
                amount_not_reported=unreported(chosen[anchor], chosen[outcome]))


def warns(base, rate):
    """Whether a rate reaches the warning ratio over rule B. Undefined without a positive rule B."""
    return rate >= Decimal(PLAN["warning_ratio"]) * base if base > 0 else None


def evaluate(rows):
    """Apply the success criterion to recorded forecasts and actual rates, always over the six planned months."""
    return _apply_criterion(rows, OUTCOME_MONTHS)


def evaluate_synthetic(rows):
    """The same calculation for the six invented months of the demonstration. It accepts no planned month."""
    return dict(data="synthetic", **_apply_criterion(rows, SYNTHETIC_OUTCOME_MONTHS))


def _apply_criterion(rows, planned):
    names = [row["outcome_month"] for row in rows]
    if len(set(names)) != len(names) or not set(names) <= set(planned):
        raise ValueError("Repeated or unplanned outcome month")
    rows = sorted(rows, key=lambda row: row["outcome_month"])
    rates_given = [row[key] for row in rows for key in (*RULES, "actual")]
    if any(not isinstance(rate, Decimal) or not rate.is_finite() or record(Fraction(rate) / 100) != rate
           for rate in rates_given):
        raise ValueError("Invalid rate")
    errors = [{rule: abs(row[rule] - row["actual"]) for rule in RULES} for row in rows]
    months = [dict(row, error=error, warning=warns(row["B"], row["C"]), high_loss=warns(row["B"], row["actual"]))
              for row, error in zip(rows, errors)]
    missing = [name for name in planned if name not in names]
    if missing:
        return dict(verdict="incomplete", missing_months=missing, mean_error=None, opponents=None, wins=None, months=months)
    total = {rule: sum(error[rule] for error in errors) for rule in RULES}
    lowest = min(total["A"], total["B"])
    opponents = [rule for rule in ("A", "B") if total[rule] == lowest]
    wins = sum(all(error["C"] < error[rule] for rule in opponents) for error in errors)
    success = total["C"] < lowest and wins >= PLAN["required_wins"]
    return dict(verdict="success" if success else "no_success", missing_months=[],
                mean_error={rule: record(Fraction(total[rule]) / len(rows) / 100) for rule in RULES},
                opponents=opponents, wins=wins, months=months)


def synthetic_months():
    """Twelve invented months of 400 invented loans, drawn from hashes so that every system gives the same."""
    def draw(*key):
        return int.from_bytes(hashlib.sha256(repr(key).encode()).digest()[:4], "big") % 100

    days, balance = [15 * (draw("days", i) % 7) for i in range(400)], [100 + draw("balance", i) for i in range(400)]
    months = {}
    for number in range(1, 13):
        loans = {}
        for i in range(400):
            charged = 0
            if balance[i] and days[i] >= 90 and draw("loss", number, i) < 30:
                charged, balance[i] = balance[i], 0
            elif balance[i]:
                step = draw("move", number, i)
                days[i] = min(120, days[i] + 30) if step < 25 else 0 if step > 85 else days[i]
            stated = balance[i] and draw("stated", number, i) >= 3
            loans[f"synthetic-{i}"] = Loan(Decimal(balance[i]), Decimal(days[i]) if stated else None, Decimal(charged))
        months[f"2001-{number:02}"] = loans
    return months


def demo():
    months = synthetic_months()
    anchors = [f"2001-{number:02}" for number in range(5, 11)]
    forecasts = [forecast(months, anchor) for anchor in anchors]
    rows = [dict(outcome_month=item["outcome_month"], **{rule: item[rule] for rule in RULES},
                 actual=actual(months, item["anchor_month"])["rate"]) for item in forecasts]
    return dict(data="synthetic", rule_id=PLAN["rule_id"], forecasts=forecasts,
                evaluation=evaluate_synthetic(rows))


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(demo(), indent=2, default=str))
