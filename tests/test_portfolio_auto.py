import importlib.util
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path("benchmarks").resolve()))
spec = importlib.util.spec_from_file_location("portfolio_auto", Path("benchmarks/portfolio_auto.py"))
portfolio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portfolio)

Loan = portfolio.Loan


def loan(balance, days=0, charged=0, recovered=0):
    def money(value):
        return None if value is None else Decimal(value)
    return Loan(money(balance), money(days), money(charged), money(recovered))


def many(start, count, *args, **kwargs):
    return {f"a{i}": loan(*args, **kwargs) for i in range(start, start + count)}


@pytest.mark.parametrize("days, expected", [
    (0, "0"), (1, "1-30"), (30, "1-30"), (31, "31-60"), (60, "31-60"), (61, "61-90"),
    (90, "61-90"), (91, "91+"), (500, "91+"), (None, None)])
def test_bucket_edges(days, expected):
    assert portfolio.bucket(None if days is None else Decimal(days)) == expected


def test_negative_delinquency_is_rejected():
    with pytest.raises(ValueError, match="delinquency"):
        portfolio.bucket(Decimal(-1))


@pytest.mark.parametrize("before, after, expected", [
    (loan(10, 0), loan(9, 0), "same"),
    (loan(10, 45), loan(9, 10), "improved"),
    (loan(10, 10), loan(9, 45), "one_bucket_worse"),
    (loan(10, 0), loan(9, 45), "two_or_more_worse"),
    (loan(10, 95), loan(0, None, charged=10), "charged_off"),
    (loan(10, 95), loan(4, 95, charged=6), "charged_off"),
    (loan(10, 0), loan(0, None), "closed"),
    (loan(10, 0), loan(9, None), "not_given"),
    (loan(10, 0), loan(None, 0), "not_given"),
    (loan(10, 0), loan(9, 0, charged=-5), "same")])
def test_move(before, after, expected):
    assert portfolio.move(before, after) == expected


def test_large_cells_keep_their_own_share():
    result = portfolio.shares({"a": (50, Decimal(75)), "b": (60, Decimal(25)), "c": (0, Decimal(0))})
    assert result == {"percent": {"a": 75.0, "b": 25.0, "c": 0.0}, "combined": None}


def test_one_small_cell_is_never_left_as_the_remainder():
    result = portfolio.shares({"a": (500, Decimal(70)), "b": (49, Decimal(10)), "c": (80, Decimal(20))})
    assert result == {"percent": {"a": 70.0, "b": None, "c": None},
                      "combined": {"members": ["b", "c"], "percent": 30.0}}


def test_small_cells_that_reach_the_minimum_together_stay_together():
    result = portfolio.shares({"a": (500, Decimal(80)), "b": (30, Decimal(10)), "c": (20, Decimal(10))})
    assert result["combined"] == {"members": ["b", "c"], "percent": 20.0}
    assert result["percent"]["a"] == 80.0


def test_small_cells_below_the_minimum_together_take_the_next_smallest():
    result = portfolio.shares({"a": (500, Decimal(60)), "b": (3, Decimal(10)), "c": (4, Decimal(10)), "d": (90, Decimal(20))})
    assert result["combined"]["members"] == ["b", "c", "d"]


def test_charge_offs_are_merged_only_when_nothing_else_is_left():
    cells = {"improved": (400, Decimal(17)), "same": (900, Decimal(69)), "charged_off": (300, Decimal(13)), "closed": (5, Decimal(1))}
    result = portfolio.shares(cells)
    assert result["combined"]["members"] == ["improved", "closed"]
    assert result["percent"]["charged_off"] == 13.0
    assert portfolio.shares({"charged_off": (300, Decimal(99)), "closed": (5, Decimal(1))})["combined"] == {
        "members": ["charged_off", "closed"], "percent": 100.0}


def test_too_few_loans_publish_nothing():
    assert portfolio.shares({"a": (20, Decimal(1)), "b": (20, Decimal(1))}) is None


def two_months():
    first = {**many(0, 100, 100, 0), **many(100, 60, 100, 45), **many(160, 200, 0, None)}
    second = {**many(0, 100, 90, 0), **many(100, 60, 0, None, charged=80, recovered=20),
              **many(160, 200, 0, None, recovered=1)}
    return [("2026-01", "2026-02-15", first), ("2026-02", "2026-03-15", second)]


def test_summary_amounts_and_rates():
    result = portfolio.summarize(two_months())
    first, second = result["monthly"]
    assert (first["loans_in_file"], first["active_loans"], first["active_balance"]) == (360, 160, 16000)
    assert first["charge_off_rate_percent"] is None and first["net_loss_rate_percent"] is None
    assert (second["charged_off"], second["charged_off_loans"]) == (4800, 60)
    assert (second["recovered"], second["recovered_loans"]) == (1400, 260)
    assert second["charge_off_rate_percent"] == 30.0
    assert second["net_loss_rate_percent"] == 21.25
    assert first["delinquency"]["percent"] == {"0": 62.5, "1-30": 0.0, "31-60": 37.5, "61-90": 0.0, "91+": 0.0}


def test_summary_transitions_are_balance_weighted_and_pooled():
    rows = portfolio.summarize(two_months())["transitions"]
    assert rows["0"]["shares"]["percent"]["same"] == 100.0
    assert rows["31-60"]["shares"]["percent"]["charged_off"] == 100.0
    assert rows["61-90"]["shares"] is None and rows["61-90"]["loan_months_rounded"] is None
    assert rows["0"]["loan_months_rounded"] == 100


@pytest.mark.parametrize("count, expected", [
    (50, 100), (51, 100), (149, 100), (150, 200), (249, 200), (250, 300), (251, 300)])
def test_loan_months_round_half_up_and_never_to_zero(count, expected):
    months = [("2026-01", "2026-02-15", many(0, count, 100, 0)), ("2026-02", "2026-03-15", many(0, count, 90, 0))]
    assert portfolio.summarize(months)["transitions"]["0"]["loan_months_rounded"] == expected


def test_missing_status_is_stated_without_a_small_number():
    months = [("2026-01", "2026-02-15", {**many(0, 100, 100, 0), **many(100, 7, 100, None)})]
    row = portfolio.summarize(months)["monthly"][0]
    assert row["status_not_given"] == "below 50 loans"
    assert row["delinquency"]["percent"]["0"] == 100.0
    months = [("2026-01", "2026-02-15", {**many(0, 100, 100, 0), **many(100, 50, 100, None)})]
    assert portfolio.summarize(months)["monthly"][0]["status_not_given"] == 33.3
    months = [("2026-01", "2026-02-15", many(0, 100, 100, 0))]
    assert portfolio.summarize(months)["monthly"][0]["status_not_given"] == 0.0


def test_missing_balance_is_counted_and_not_treated_as_zero():
    row = portfolio.summarize([("2026-01", "2026-02-15", {**many(0, 100, 100, 0), **many(100, 50, None, 0)})])["monthly"][0]
    assert (row["active_loans"], row["balance_not_given_rounded"]) == (100, 50)
    row = portfolio.summarize([("2026-01", "2026-02-15", {**many(0, 100, 100, 0), **many(100, 3, None, 0)})])["monthly"][0]
    assert row["balance_not_given_rounded"] == "below 50 loans"


def test_missing_balances_are_rounded_so_that_steps_stay_hidden():
    row = portfolio.summarize([("2026-01", "2026-02-15", {**many(0, 100, 100, 0), **many(100, 168, None, 0)})])["monthly"][0]
    assert row["balance_not_given_rounded"] == 150


@pytest.mark.parametrize("count, expected", [
    (0, 0), (50, 50), (74, 50), (75, 100), (124, 100), (125, 150), (174, 150), (175, 200), (225, 250)])
def test_missing_balances_round_half_up_in_steps_of_fifty(count, expected):
    months = [("2026-01", "2026-02-15", {**many(0, 100, 100, 0), **many(100, count, None, 0)})]
    assert portfolio.summarize(months)["monthly"][0]["balance_not_given_rounded"] == expected


def test_reversals_lower_the_amount_and_are_not_counted_as_events():
    months = two_months()
    months[1][2]["a0"] = loan(90, 0, charged=-30, recovered=-10)
    second = portfolio.summarize(months)["monthly"][1]
    assert (second["charged_off"], second["charged_off_loans"]) == (4770, 60)
    assert (second["recovered"], second["recovered_loans"]) == (1390, 260)


def test_small_event_counts_stop_publication():
    months = two_months()
    months[1][2].update(many(100, 40, 0, None))
    with pytest.raises(ValueError, match="fewer than 50"):
        portfolio.summarize(months)


def test_a_changed_loan_list_is_rejected():
    months = two_months()
    months[1][2].pop("a0")
    with pytest.raises(ValueError, match="same loans"):
        portfolio.summarize(months)


XML = ('<assetData xmlns="http://www.sec.gov/edgar/document/absee/autoloan/assetdata">{}</assetData>')
ASSET = ("<assets><assetNumber>{}</assetNumber><reportingPeriodEndingDate>{}</reportingPeriodEndingDate>"
         "<reportingPeriodActualEndBalanceAmount>{}</reportingPeriodActualEndBalanceAmount>"
         "<currentDelinquencyStatus>12</currentDelinquencyStatus>"
         "<recoveredAmount>1.25</recoveredAmount></assets>")


def test_reader(tmp_path):
    path = tmp_path / "x.xml"
    path.write_text(XML.format(ASSET.format("k1", "01-31-2026", "10.10")), encoding="utf-8")
    assert portfolio.read(path, "2026-01-31") == {"k1": Loan(Decimal("10.10"), Decimal(12), None, Decimal("1.25"))}


@pytest.mark.parametrize("assets", [
    ASSET.format("k1", "01-31-2026", "1") * 2, ASSET.format("", "01-31-2026", "1"),
    ASSET.format("k1", "02-28-2026", "1"), ASSET.format("k1", "01-31-2026", "NaN"), ""])
def test_reader_rejects_bad_files_without_naming_a_loan(tmp_path, assets):
    path = tmp_path / "x.xml"
    path.write_text(XML.format(assets), encoding="utf-8")
    with pytest.raises(ValueError) as error:
        portfolio.read(path, "2026-01-31")
    assert "k1" not in str(error.value)


def test_saved_report_agrees_with_the_published_auto_studies():
    report = json.loads(portfolio.REPORT.read_bytes())
    assert portfolio.encode(report) == portfolio.REPORT.read_bytes()
    assert report["source_manifest_sha256"] == portfolio.digest(portfolio.MANIFEST)
    monthly = {row["month"]: row for row in report["monthly"]}
    pilot = json.loads(Path("reports/bridgecrest-2024-1-pilot.json").read_bytes())["monthly"]
    for row in pilot:
        ours = monthly[row["month"]]
        assert (ours["filed"], ours["loans_in_file"]) == (row["filed"], row["rows"])
        assert (ours["active_loans"], ours["charged_off_loans"]) == (row["positive_balance"], row["positive_chargeoffs"])
    cohorts = json.loads(Path("reports/auto-transfer.json").read_bytes())["training"]["cohorts"]
    assert [monthly[f"2026-0{i}"]["active_loans"] for i in (1, 2, 3)] == [c["positive_balance"] for c in cohorts]


def test_saved_report_rates_and_shares_add_up():
    report = json.loads(portfolio.REPORT.read_bytes())
    rows = report["monthly"]
    assert [row["month"] for row in rows] == [f"2026-{i:02}" for i in range(1, 11)]
    for before, row in zip(rows, rows[1:]):
        rate = 100 * row["charged_off"] / before["active_balance"]
        net = 100 * (row["charged_off"] - row["recovered"]) / before["active_balance"]
        assert row["charge_off_rate_percent"] == pytest.approx(rate, abs=.0051)
        assert row["net_loss_rate_percent"] == pytest.approx(net, abs=.0051)
    tables = [row["delinquency"] for row in rows] + [row["shares"] for row in report["transitions"].values()]
    for table in tables:
        shown = [value for value in table["percent"].values() if value is not None]
        hidden = [name for name, value in table["percent"].items() if value is None]
        assert hidden == (table["combined"]["members"] if table["combined"] else [])
        assert sum(shown) + (table["combined"]["percent"] if table["combined"] else 0) == pytest.approx(100, abs=.4)
