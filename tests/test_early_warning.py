"""Synthetic data only. No test reads a data file of the study."""
import hashlib
import importlib.util
import itertools
import json
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("early_warning", Path("benchmarks/early_warning.py"))
warning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(warning)

Loan = warning.Loan
DEMO_SHA256 = "6b5540cf453605a9713b9a47de755d1129154a56be0b5680fc26b9615d22282d"


def loan(balance, days=0, charged=0):
    return Loan(*(None if value is None else Decimal(value) for value in (balance, days, charged)))


def pool():
    """Loan L is always 75 days late with a balance of 100, loan C is current with 300.

    Losses: March 10 and 3, April 20 and 0, May 30 and 3. January, February and March are the three periods
    known at the end of May, with rates of 3.25%, 5% and 8.25%.
    """
    losses = {"01": (0, 0), "02": (0, 0), "03": (10, 3), "04": (20, 0), "05": (30, 3)}
    return {f"2001-{month}": {"L": loan(100, 75, late), "C": loan(300, 0, current)}
            for month, (late, current) in losses.items()}


@pytest.mark.parametrize("days, group", [
    (0, "0"), (1, "1-30"), (30, "1-30"), (31, "31-60"), (60, "31-60"), (61, "61-90"), (90, "61-90"),
    (91, "91+"), (120, "91+"), (999, "91+"), (None, "not_reported")])
def test_group_boundaries(days, group):
    assert warning.group(None if days is None else Decimal(days)) == group


@pytest.mark.parametrize("days", ["-1", "30.5", "NaN", "Infinity"])
def test_invalid_delinquency_is_rejected(days):
    with pytest.raises(ValueError, match="delinquency"):
        warning.group(Decimal(days))


@pytest.mark.parametrize("days", [30, 30.0, "30", True])
def test_delinquency_of_another_type_is_rejected(days):
    with pytest.raises(ValueError, match="delinquency"):
        warning.group(days)


@pytest.mark.parametrize("month, step, expected", [
    ("2026-12", 1, "2027-01"), ("2027-01", -4, "2026-09"), ("2026-10", 2, "2026-12"), ("2026-05", 0, "2026-05")])
def test_month_arithmetic(month, step, expected):
    assert warning.shift(month, step) == expected


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "26-01", "2026-00", "2026-01-31", ""])
def test_invalid_month_is_rejected(month):
    with pytest.raises(ValueError, match="month"):
        warning.shift(month, 1)


def test_rules_a_and_b_use_the_three_known_periods():
    result = warning.forecast(pool(), "2001-05")
    assert (result["anchor_month"], result["outcome_month"]) == ("2001-05", "2001-07")
    assert result["A"] == Decimal("8.250000")
    assert result["B"] == Decimal("5.500000")


def test_rule_c_equals_b_when_the_mix_never_changes():
    result = warning.forecast(pool(), "2001-05")
    assert result["C"] == result["B"]


def test_rule_c_rises_when_loans_move_to_a_worse_group():
    months = pool()
    months["2001-05"]["C"] = loan(300, 75, 3)
    result = warning.forecast(months, "2001-05")
    assert result["C"] == Decimal("20.000000")
    assert (result["A"], result["B"]) == (Decimal("8.250000"), Decimal("5.500000"))


def test_rule_c_averages_three_rates_and_does_not_pool_balances():
    months = pool()
    months["2001-01"]["L"] = loan(400, 75)
    # Late group: 10/400, 20/100 and 30/100 give 17.5%. Pooled they would give 10%.
    # Current group: 3/300, 0 and 3/300 give 2/3%.
    assert warning.forecast(months, "2001-05")["C"] == Decimal("4.875000")


def test_unreported_status_is_its_own_group():
    months = {name: {key: item._replace(days=None) if key == "L" else item for key, item in loans.items()}
              for name, loans in pool().items()}
    months["2001-05"]["C"] = loan(300, None, 3)
    result = warning.forecast(months, "2001-05")
    assert result["C"] == Decimal("20.000000")
    assert result["groups_without_history"] == []


def test_a_group_absent_in_one_period_uses_the_other_periods():
    months = pool()
    months["2001-01"]["L"] = loan(100, 45)
    # Late group: only 20% and 30%, so 25%.
    assert warning.forecast(months, "2001-05")["C"] == Decimal("6.750000")


def test_a_group_without_any_history_uses_rule_b_and_is_named():
    months = pool()
    months["2001-05"]["L"] = loan(100, None, 30)
    result = warning.forecast(months, "2001-05")
    # 100 at 5.5% and 300 at 2/3%.
    assert result["C"] == Decimal("1.875000")
    assert result["groups_without_history"] == ["not_reported"]


def test_closed_loans_and_missing_balances_are_not_active():
    months = pool()
    for loans in months.values():
        loans["Z"], loans["M"], loans["N"] = loan(0, 75, 50), loan(None, 75, 50), loan(-5, 75, 50)
    assert warning.forecast(months, "2001-05") == warning.forecast(pool(), "2001-05")


def test_a_loan_charged_off_in_between_stays_in_the_denominator():
    months = pool()
    months["2001-02"]["L"] = loan(0, None, 100)
    # January is judged by losses in March only, so 13 of 400. In February only loan C is active, so 0 of 300.
    result = warning.forecast(months, "2001-05")
    assert result["B"] == Decimal("3.833333")


def test_reversals_lower_the_rate_and_an_absent_amount_adds_nothing():
    months = pool()
    months["2001-05"].update(L=loan(100, 75, -30), C=loan(300, 0, None))
    assert warning.forecast(months, "2001-05")["A"] == Decimal("-7.500000")


def test_later_months_never_change_a_forecast():
    months = pool()
    expected = warning.forecast(months, "2001-05")
    months["2001-06"] = {"L": loan(1, 0, 99), "C": loan(1, 0, 299)}
    months["2001-07"] = {"other": loan(1)}
    assert warning.forecast(months, "2001-05") == expected


def test_order_of_loans_and_months_never_changes_a_forecast():
    months = {name: dict(reversed(loans.items())) for name, loans in reversed(pool().items())}
    assert warning.forecast(months, "2001-05") == warning.forecast(pool(), "2001-05")


@pytest.mark.parametrize("missing", ["2001-01", "2001-02", "2001-03", "2001-04", "2001-05"])
def test_every_one_of_the_five_months_is_required(missing):
    months = pool()
    del months[missing]
    with pytest.raises(ValueError, match=f"needs {missing}"):
        warning.forecast(months, "2001-05")


def test_a_changed_loan_list_is_rejected_without_naming_a_loan():
    months = pool()
    months["2001-04"]["secret-key"] = loan(1)
    with pytest.raises(ValueError, match="same loans") as error:
        warning.forecast(months, "2001-05")
    assert "secret-key" not in str(error.value)


@pytest.mark.parametrize("field, value", [
    ("balance", Decimal("NaN")), ("balance", 1.5), ("charged", Decimal("Infinity")), ("charged", "3"), ("balance", True)])
def test_invalid_amounts_are_rejected(field, value):
    months = pool()
    months["2001-03"]["L"] = months["2001-03"]["L"]._replace(**{field: value})
    with pytest.raises(ValueError, match="amount"):
        warning.forecast(months, "2001-05")


def test_a_month_without_active_loans_is_rejected():
    months = pool()
    months["2001-05"] = {key: loan(0) for key in months["2001-05"]}
    with pytest.raises(ValueError, match="no active balance"):
        warning.forecast(months, "2001-05")


def test_actual_rate_uses_the_same_loans_and_denominator():
    months = pool()
    months["2001-05"]["Z"] = loan(0)
    assert warning.actual({"2001-03": months["2001-03"], "2001-05": {k: months["2001-05"][k] for k in "LC"}},
                          "2001-03") == {"outcome_month": "2001-05", "rate": Decimal("8.250000"), "amount_not_reported": "none"}


def test_unreported_amounts_are_disclosed_without_a_small_number():
    first = {f"a{i}": loan(100) for i in range(100)}

    def rate(absent):
        second = {f"a{i}": loan(100, 0, None if i < absent else 1) for i in range(100)}
        return warning.actual({"2001-01": first, "2001-03": second}, "2001-01")["amount_not_reported"]
    assert [rate(0), rate(1), rate(49), rate(50)] == ["none", "below 50 loans", "below 50 loans", "50.0% of balance"]


def test_a_forecast_discloses_unreported_amounts_of_its_past_months():
    months = {month: {f"a{i}": loan(100, 0, 1) for i in range(100)} for month in pool()}
    clean = {"2001-03": "none", "2001-04": "none", "2001-05": "none"}
    assert warning.forecast(months, "2001-05")["history_amounts_not_reported"] == clean
    months["2001-04"] = {key: loan(100, 0, None) for key in months["2001-04"]}
    result = warning.forecast(months, "2001-05")
    assert result["history_amounts_not_reported"] == clean | {"2001-04": "100.0% of balance"}
    assert result["B"] == Decimal("0.666667")


@pytest.mark.parametrize("percent, expected", [
    ("0.0000005", "0.000001"), ("0.0000015", "0.000002"), ("0.0000025", "0.000003"), ("-0.0000005", "-0.000001"),
    ("0.00000049", "0")])
def test_recorded_rates_round_ties_away_from_zero(percent, expected):
    assert warning.record(Fraction(percent) / 100) == Decimal(expected)


MONTHS = warning.PLAN["outcome_months"]


def rows(errors_a, errors_b, errors_c):
    """Six months with an actual rate of 2% and forecasts that miss it by the given points."""
    return [{"outcome_month": month, "actual": Decimal(2), "A": 2 - Decimal(a), "B": 2 - Decimal(b), "C": 2 + Decimal(c)}
            for month, a, b, c in zip(MONTHS, errors_a, errors_b, errors_c, strict=True)]


@pytest.mark.parametrize("b, c, expected", [
    ("2.000000", "2.200000", True), ("2.000000", "2.199999", False), ("2.000000", "2.500000", True),
    ("2.000000", "1.000000", False), ("0", "1", None), ("-1", "1", None)])
def test_warning_threshold_is_inclusive_and_needs_a_positive_base(b, c, expected):
    assert warning.warns(Decimal(b), Decimal(c)) is expected


def test_five_wins_and_a_lower_mean_error_succeed():
    result = warning.evaluate(rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 5 + ["0.25"]))
    assert (result["verdict"], result["wins"], result["opponents"]) == ("success", 5, ["A"])
    assert result["mean_error"] == {"A": Decimal("0.200000"), "B": Decimal("0.300000"), "C": Decimal("0.125000")}


def test_four_wins_are_not_enough():
    result = warning.evaluate(rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 4 + ["0.25"] * 2))
    assert (result["verdict"], result["wins"]) == ("no_success", 4)
    assert result["mean_error"]["C"] < result["mean_error"]["A"]


def test_five_wins_with_a_higher_mean_error_fail():
    result = warning.evaluate(rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 5 + ["2"]))
    assert (result["verdict"], result["wins"]) == ("no_success", 5)


def test_five_wins_with_an_equal_mean_error_fail():
    result = warning.evaluate(rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 5 + ["0.7"]))
    assert result["mean_error"]["C"] == result["mean_error"]["A"]
    assert (result["verdict"], result["wins"]) == ("no_success", 5)


def test_an_equal_error_is_not_a_win():
    result = warning.evaluate(rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 4 + ["0.2"] * 2))
    assert (result["verdict"], result["wins"]) == ("no_success", 4)


def test_the_opponent_is_the_simple_rule_with_the_lower_mean_error():
    # B is better on average. C beats B in all six months although A is better than C in two of them.
    result = warning.evaluate(rows(["0.05", "0.05", "1", "1", "1", "1"], ["0.2"] * 6, ["0.1"] * 6))
    assert (result["verdict"], result["opponents"], result["wins"]) == ("success", ["B"], 6)


def test_after_a_tie_of_the_simple_rules_both_must_be_beaten():
    result = warning.evaluate(rows(["0.1", "0.3"] * 3, ["0.3", "0.1"] * 3, ["0.15"] * 6))
    assert (result["opponents"], result["wins"], result["verdict"]) == (["A", "B"], 0, "no_success")


def test_a_missing_month_prevents_a_verdict():
    result = warning.evaluate(rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 6)[:-1])
    assert (result["verdict"], result["missing_months"]) == ("incomplete", ["2027-05"])
    assert result["wins"] is None and result["mean_error"] is None
    assert len(result["months"]) == 5


def test_the_evaluation_window_is_the_six_planned_months():
    assert warning.OUTCOME_MONTHS == ("2026-12", "2027-01", "2027-02", "2027-03", "2027-04", "2027-05")
    assert list(warning.OUTCOME_MONTHS) == json.loads(Path("benchmarks/early_warning_plan.json").read_bytes())["outcome_months"]


def test_a_caller_cannot_choose_the_evaluation_window():
    data = rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 6)[:5]
    window = [row["outcome_month"] for row in data]
    with pytest.raises(TypeError):
        warning.evaluate(data, window)
    with pytest.raises(TypeError):
        warning.evaluate(data, outcome_months=window)


def test_the_loaded_plan_cannot_be_changed():
    for name in warning.PLAN:
        with pytest.raises(TypeError):
            warning.PLAN[name] = None
    with pytest.raises(TypeError):
        warning.PLAN["delinquency_groups"]["0"] = None
    assert not any(isinstance(value, (list, dict)) for value in warning.PLAN.values())


@pytest.mark.parametrize("count", range(6))
def test_no_partial_sample_gets_a_verdict(count):
    # Rule C wins every month, so only the missing months stand in the way of a success.
    data = rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 6)
    assert warning.evaluate(data)["verdict"] == "success"
    for chosen in itertools.combinations(data, count):
        result = warning.evaluate(list(chosen))
        given = [row["outcome_month"] for row in chosen]
        assert result["verdict"] == "incomplete"
        assert result["missing_months"] == [month for month in MONTHS if month not in given]
        assert result["wins"] is None and result["mean_error"] is None and result["opponents"] is None


def test_the_synthetic_evaluation_accepts_invented_months_only():
    data = rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 6)
    with pytest.raises(ValueError, match="month"):
        warning.evaluate_synthetic(data)
    invented = [dict(row, outcome_month=f"2001-{number:02}") for number, row in enumerate(data, 7)]
    result = warning.evaluate_synthetic(invented)
    assert (result["data"], result["verdict"]) == ("synthetic", "success")
    assert warning.evaluate_synthetic(invented[:5])["verdict"] == "incomplete"
    with pytest.raises(ValueError, match="month"):
        warning.evaluate(invented)


@pytest.mark.parametrize("change", ["2026-11", "2026-12"])
def test_other_months_and_repeated_months_are_rejected(change):
    data = rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 6)
    data[3]["outcome_month"] = change
    with pytest.raises(ValueError, match="month"):
        warning.evaluate(data)


@pytest.mark.parametrize("value", [None, 2.0, Decimal("NaN"), Decimal("2.1234567")])
def test_an_invalid_rate_is_rejected(value):
    data = rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 6)
    data[2]["C"] = value
    with pytest.raises(ValueError, match="rate"):
        warning.evaluate(data)


def test_warnings_are_reported_and_do_not_change_the_verdict():
    data = rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 6)
    result = warning.evaluate(data)
    # B is 1.7 and C is 2.1, so every month warns, and the actual 2.0 is also at least 1.87.
    assert all(row["warning"] is True and row["high_loss"] is True for row in result["months"])
    data[0]["actual"] = Decimal("1.80")
    row = warning.evaluate(data)["months"][0]
    assert (row["warning"], row["high_loss"]) == (True, False)


def test_evaluation_does_not_depend_on_the_order_of_months():
    data = rows(["0.2"] * 6, ["0.3"] * 6, ["0.1"] * 5 + ["0.25"])
    assert warning.evaluate(data[::-1]) == warning.evaluate(data)


def test_demo_is_synthetic_and_repeats_byte_for_byte():
    runs = [subprocess.run([sys.executable, "benchmarks/early_warning.py"], capture_output=True, check=True).stdout
            for _ in range(2)]
    assert runs[0] == runs[1]
    result = json.loads(runs[0])
    assert result["data"] == "synthetic" and len(result["forecasts"]) == 6
    assert result["evaluation"]["verdict"] in ("success", "no_success")
    assert hashlib.sha256(runs[0].replace(b"\r\n", b"\n")).hexdigest() == DEMO_SHA256


def test_the_script_offers_no_way_to_read_a_data_file():
    run = subprocess.run([sys.executable, "benchmarks/early_warning.py", "--data", "data/raw"], capture_output=True)
    assert run.returncode == 2 and not run.stdout


def test_plan_and_specification_match_their_digests():
    lines = Path("benchmarks/early_warning_plan.sha256").read_text(encoding="utf-8").splitlines()
    pins = {name: digest for digest, name in (line.split("  ") for line in lines)}
    assert set(pins) == {"benchmarks/early_warning_plan.json", "docs/early-warning.md"}
    for name, digest in pins.items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest
