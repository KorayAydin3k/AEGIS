"""Invented loans only. No test reads an SEC file."""
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path("benchmarks").resolve()))
import portfolio_concentration as concentration

Loan = concentration.Loan
MONTHS = [f"2026-{i:02}" for i in range(1, 11)]
REPORT = Path("reports/portfolio-concentration.json")


def many(prefix, count, state="TX", make="FORD", amount=21000, year=2018, balance=100, days=0):
    return {f"loan-{prefix}-{i:05}": Loan(Decimal(balance), state, make, Decimal(amount), year, Decimal(days))
            for i in range(count)}


def pool():
    """Six states, eleven makes, five amount bands and years with thin ends. Every plain group is large."""
    rows = {}
    for i, (state, balance) in enumerate((("TX", 300), ("FL", 200), ("GA", 100), ("CA", 90), ("NC", 80), ("OH", 70))):
        for j in range(11):
            rows |= many(f"{state}{j}", 60, state, f"MAKE {chr(65 + j)}", (12000, 16000, 21000, 26000, 31000)[(i + j) % 5],
                         2014 + j % 5, balance + j)
    rows |= many("old", 20, year=2009) | many("older", 40, year=2012) | many("new", 30, year=2021) | many("newer", 30, year=2020)
    return rows


def ten(rows):
    return [(month, dict(rows)) for month in MONTHS]


def totals(months):
    return {m: (len(rows), int(round(sum(r.balance for r in rows.values())))) for m, rows in months}


def build(months):
    return concentration.summarize(months)


# Reading

def exhibit(tmp_path, *loans, end="10-31-2026"):
    fields = dict(reportingPeriodEndingDate=end, reportingPeriodActualEndBalanceAmount="100.50", obligorGeographicLocation="TX",
                  vehicleManufacturerName="Ford", originalLoanAmount="21000.00", vehicleModelYear="2018", currentDelinquencyStatus="0")
    body = "".join("<assets>" + "".join(f"<{k}>{v}</{k}>" for k, v in {**fields, **loan}.items() if v is not None) + "</assets>"
                   for loan in loans)
    path = tmp_path / "2026-10.xml"
    path.write_text(f'<assetData xmlns="{concentration.NS[1:-1]}">{body}</assetData>')
    return path


def test_reader_keeps_active_loans_only(tmp_path):
    path = exhibit(tmp_path, {"assetNumber": "SECRET1"},
                   {"assetNumber": "SECRET2", "reportingPeriodActualEndBalanceAmount": "0"},
                   {"assetNumber": "SECRET3", "reportingPeriodActualEndBalanceAmount": None},
                   {"assetNumber": "SECRET4", "reportingPeriodActualEndBalanceAmount": "0", "obligorGeographicLocation": None})
    active, numbers = concentration.read(path, "2026-10-31")
    assert active == {"SECRET1": Loan(Decimal("100.50"), "TX", "FORD", Decimal(21000), 2018, Decimal(0))}
    assert numbers == {"SECRET1", "SECRET2", "SECRET3", "SECRET4"}


@pytest.mark.parametrize("loan", [
    {"obligorGeographicLocation": None}, {"obligorGeographicLocation": "Texas SECRETVALUE"}, {"vehicleManufacturerName": None},
    {"vehicleManufacturerName": " - "}, {"originalLoanAmount": None}, {"originalLoanAmount": "0"}, {"originalLoanAmount": "-5"},
    {"originalLoanAmount": "SECRETVALUE"}, {"originalLoanAmount": "NaN"}, {"vehicleModelYear": None}, {"vehicleModelYear": "18"},
    {"vehicleModelYear": "SECRETVALUE"}, {"reportingPeriodActualEndBalanceAmount": "SECRETVALUE"}, {"assetNumber": None},
    {"reportingPeriodEndingDate": "09-30-2026"}])
def test_reader_rejects_unusable_loans_without_naming_them(tmp_path, loan):
    with pytest.raises(ValueError) as error:
        concentration.read(exhibit(tmp_path, {"assetNumber": "SECRET1", **loan}), "2026-10-31")
    assert "SECRET" not in str(error.value)
    assert error.value.__context__ is None or error.value.__suppress_context__


def test_reader_rejects_a_repeated_loan_number(tmp_path):
    with pytest.raises(ValueError) as error:
        concentration.read(exhibit(tmp_path, {"assetNumber": "SECRET1"}, {"assetNumber": "SECRET1"}), "2026-10-31")
    assert "SECRET" not in str(error.value)


@pytest.mark.parametrize("raw, expected", [
    ("Ford", "FORD"), (" mercedes-benz ", "MERCEDES BENZ"), ("MERCEDES  BENZ", "MERCEDES BENZ"), ("Ram.", "RAM")])
def test_make_spelling(raw, expected):
    assert concentration.fold(raw) == expected


# Groups

@pytest.mark.parametrize("amount, label", [
    ("14999.99", "Under 15,000"), ("15000", "15,000 to under 20,000"), ("19999.99", "15,000 to under 20,000"), ("20000", "20,000 to under 25,000"),
    ("25000", "25,000 to under 30,000"), ("30000", "30,000 and over")])
def test_amount_edges(amount, label):
    assert concentration.band(Decimal(amount)) == label


def counts(**months):
    return {month: Counter(row) for month, row in months.items()}


def test_a_group_of_49_in_one_month_is_never_named():
    table = counts(a={"TX": 500, "FL": 50, "GA": 80}, b={"TX": 500, "FL": 49, "GA": 80})
    # FL alone would be the remainder of 49, so GA joins it.
    assert concentration.named(table) == {"TX"}
    table = counts(a={"TX": 500, "FL": 50, "GA": 80}, b={"TX": 500, "FL": 50, "GA": 80})
    assert concentration.named(table) == {"TX", "FL", "GA"}


def test_other_may_be_empty_or_large_in_every_month():
    assert concentration.named(counts(a={"TX": 500, "FL": 30, "GA": 30}, b={"TX": 500, "FL": 25, "GA": 25})) == {"TX"}
    assert concentration.named(counts(a={"TX": 500, "FL": 90, "GA": 0}, b={"TX": 500, "FL": 90, "GA": 1})) == {"TX"}
    assert concentration.named(counts(a={"TX": 20, "FL": 30})) == set()


def test_years_merge_from_both_ends_by_count_only():
    one = {2009: 20, 2012: 29, 2013: 200, 2014: 90, 2015: 70, 2020: 60, 2021: 40, 2022: 5}
    two = {**one, 2012: 30}
    labels = concentration.years(counts(a=one, b=two))
    # 2009 and 2012 hold 49 loans in the first month, so 2013 joins them.
    assert labels == {2009: "2013 and earlier", 2012: "2013 and earlier", 2013: "2013 and earlier", 2014: "2014", 2015: "2015",
                      2020: "2020 and later", 2021: "2020 and later", 2022: "2020 and later"}


def test_a_thin_year_in_the_middle_joins_the_year_before():
    table = counts(a={2013: 60, 2014: 60, 2015: 60, 2016: 60, 2017: 60}, b={2013: 60, 2014: 60, 2015: 49, 2016: 60, 2017: 60})
    assert concentration.years(table) == {
        2013: "2013 and earlier", 2014: "2014 to 2015", 2015: "2014 to 2015", 2016: "2016", 2017: "2017 and later"}
    table = counts(a={2013: 60, 2014: 10, 2015: 60})
    assert concentration.years(table) == {2013: "2014 and earlier", 2014: "2014 and earlier", 2015: "2015 and later"}


@pytest.mark.parametrize("row", [{2013: 60}, {2013: 40, 2014: 40}, {2013: 49, 2014: 60, 2015: 1}, {}])
def test_years_are_withheld_when_the_ends_meet(row):
    assert concentration.years(counts(a=row)) is None


# Measures

def test_october_tables():
    report = build(ten(pool()))
    state = {row["group"]: row for row in report["dimensions"]["state"]}
    rows = pool().values()
    whole = sum(r.balance for r in rows)
    texas = [r.balance for r in rows if r.state == "TX"]
    assert state["TX"] == {"group": "TX", "share_percent": float(round(100 * sum(texas) / whole, 1)), "loans_rounded": 800}
    assert len(texas) == 780
    assert [row["group"] for row in report["dimensions"]["original_amount"]] == list(concentration.BANDS)
    assert [row["group"] for row in report["dimensions"]["model_year"]] == [
        "2012 and earlier", "2014", "2015", "2016", "2017", "2018", "2020 and later"]
    assert [row["group"] for row in report["dimensions"]["state"]][:2] == ["TX", "FL"]
    assert report["active_loans"] == len(pool()) and report["active_balance"] == whole


def test_other_comes_last_even_when_it_is_the_largest():
    rows = many("a", 60, "TX", balance=10) | {k: v for i in range(40) for k, v in many(f"s{i}", 40, "ABCDEFGH"[i // 8] + "ABCDEFGH"[i % 8], balance=500).items()}
    report = build(ten(rows))
    assert [row["group"] for row in report["dimensions"]["state"]] == ["TX", "Other"]
    assert report["series"]["state"][0]["top5_percent"] is None


def test_other_never_fills_a_place_in_the_top_five():
    rows = {k: v for state in ("TX", "FL", "GA", "CA") for k, v in many(state, 100, state).items()}
    rows |= many("wy", 30, "WY", balance=900) | many("vt", 30, "VT", balance=900)
    report = build(ten(rows))
    assert len(report["dimensions"]["state"]) == 5
    assert {row["top5_percent"] for row in report["series"]["state"]} == {None}


@pytest.mark.parametrize("count, expected", [(50, 50), (74, 50), (75, 100), (125, 150), (621, 600), (1242, 1250)])
def test_loan_counts_round_half_up_to_50(count, expected):
    report = build(ten(many("a", count, balance=1) | many("b", 9000, "FL")))
    assert {r["group"]: r["loans_rounded"] for r in report["dimensions"]["state"]}["TX"] == expected


def changing():
    """TX to NC lead first. In later months OH replaces NC."""
    base = {s: many(s, 1000, s, balance=b) for s, b in (("TX", 900), ("FL", 800), ("GA", 700), ("CA", 600), ("NC", 500), ("OH", 400))}
    first = {k: v for rows in base.values() for k, v in rows.items()}
    later = first | many("OH", 1000, "OH", balance=550)
    return [(m, first if i < 5 else later) for i, m in enumerate(MONTHS)]


def test_top_five_is_ranked_anew_in_every_month():
    series = build(changing())["series"]["state"]
    assert [row["month"] for row in series] == MONTHS
    assert series[0]["top5_percent"] == 89.7  # 3,500 of 3,900
    assert series[9]["top5_percent"] == 87.7  # 3,550 of 4,050, and not 86.4 for the first five
    assert series[0]["top10_percent"] is None


def test_equal_groups_at_the_edge_do_not_change_the_share():
    rows = {k: v for s, b in (("TX", 900), ("FL", 800), ("GA", 700), ("CA", 600), ("NC", 500), ("OH", 500)) for k, v in many(s, 1000, s, balance=b).items()}
    backwards = dict(reversed(rows.items()))
    assert build(ten(rows)) == build(ten(backwards))


def test_hhi_counts_other_as_one_group():
    rows = many("a", 60, "TX", balance=100) | many("b", 60, "FL", balance=60) | many("c", 40, "GA", balance=30) | many("d", 40, "CA", balance=30)
    # 6,000 / 3,600 / 2,400 of 12,000
    assert {row["hhi"] for row in build(ten(rows))["series"]["state"]} == {3800}


def test_largest_loans_take_exactly_n_whatever_the_order():
    rows = many("a", 60, balance=1000) | many("b", 5940, balance=100) | many("c", 14, balance=100)
    result = build(ten(rows))["largest_loans"]
    assert [row["percent_of_loans"] for row in result] == [1, 5, 10]
    # 6,014 loans: n is 61, 301 and 602. The first cutoff falls among equal balances.
    total = 60 * 1000 + 5954 * 100
    assert [row["share_percent"] for row in result] == [
        float(round(Decimal(100 * (60000 + 100 * (n - 60))) / total, 1)) for n in (61, 301, 602)]
    assert [row["loans_rounded"] for row in result] == [50, 300, 600]
    assert build(ten(dict(reversed(rows.items()))))["largest_loans"] == result


def test_largest_loans_are_withheld_below_the_minimum():
    result = build(ten(many("a", 4900)))["largest_loans"]
    assert result[0] == {"percent_of_loans": 1, "loans_rounded": None, "share_percent": None}
    assert build(ten(many("a", 4901)))["largest_loans"][0]["loans_rounded"] == 50


# Disclosure. Each value is a (month, name, loans, published by) entry.

def entry(name, numbers, own=True, month="2026-10"):
    return concentration.Value(month, name, frozenset(numbers), own)


ALL = entry("all", range(1000), own=False)


def test_audit_accepts_large_groups_and_differences():
    concentration.audit([ALL, entry("top 5", range(500)), entry("top 10", range(550)), entry("group", range(50))])


@pytest.mark.parametrize("values", [
    [entry("group", range(49))],
    [entry("group", range(951))],
    [entry("top 5", range(500)), entry("top 10", range(549))],
    [entry("largest 1%", range(100)), entry("largest 5%", range(149))],
    [entry("group", range(100)), entry("stage 3A group", range(101), own=False)],
    [entry("named", range(900)), entry("same dimension, second grouping", range(930))],
], ids=["small", "complement", "top 10 minus top 5", "largest loans", "with 3A", "two groupings"])
def test_audit_stops_on_small_groups(values):
    with pytest.raises(ValueError) as error:
        concentration.audit([ALL, *values])
    assert not any(c.isdigit() for c in str(error.value))


def test_audit_compares_only_values_of_one_month_and_leaves_3a_alone():
    concentration.audit([ALL, entry("a", range(500)), entry("all", range(1000), False, "2026-09"), entry("a", range(510), True, "2026-09")])
    concentration.audit([ALL, entry("stated", range(990), own=False), entry("group", range(500))])


def reachable(first, second, total):
    """Every size of the top left cell over all tables of two rows and two columns whose margins lie in the intervals."""
    return {cell for a in range(first[0], first[1] + 1) for b in range(second[0], second[1] + 1)
            for cell in range(min(a, b) + 1) if a + b - cell <= total}


@pytest.mark.parametrize("first, second, total", [
    ((3, 3), (4, 4), 10), ((7, 7), (6, 6), 10), ((3, 5), (4, 6), 10), ((6, 8), (7, 9), 10), ((9, 9), (10, 10), 10), ((2, 9), (1, 1), 12)])
def test_overlap_bounds_are_reached_and_never_exceeded(first, second, total):
    sizes = reachable(first, second, total)
    assert concentration.overlap(first, second, total) == (min(sizes), max(sizes))
    assert sizes == set(range(min(sizes), max(sizes) + 1))


def test_the_smaller_margin_is_no_lower_bound():
    """Two large groups can share a few loans. The report must not claim otherwise."""
    rows = many("a", 930, "TX", "FORD") | many("b", 10, "TX", "KIA") | many("c", 990, "FL", "KIA") | many("d", 60, "FL", "FORD")
    concentration.combine(build(ten(rows)))
    assert sum(loan.state == "TX" and loan.make == "KIA" for loan in rows.values()) == 10
    assert concentration.overlap((940, 940), (1000, 1000), 1990) == (0, 940)


def test_rounded_counts_and_the_total_give_the_margins():
    assert concentration.margins([100, 50], 150) == [(76, 100), (50, 74)]
    assert concentration.margins([100, 50], 125) == [(75, 75), (50, 50)]
    assert concentration.margins([1000], 990) == [(990, 990)]


def tables(total=1000, **groups):
    """A report with the published counts only."""
    return dict(active_loans=total, largest_loans=[dict(percent_of_loans=n, loans_rounded=None) for n in (1, 5, 10)],
                dimensions={name: rows and [dict(loans_rounded=n) for n in rows] for name, rows in groups.items()})


def test_combinations_of_large_groups_are_accepted():
    concentration.combine(tables(state=[500, 500], make=[950, 50], model_year=None))
    concentration.combine(full())


@pytest.mark.parametrize("report", [
    tables(state=[500, 500], make=[950, 0]),
    tables(99, state=[100], make=[50, 50]),
    tables(1000, state=[1000], make=[500, 400]),
    {**tables(1000, state=[1000]), "largest_loans": [dict(percent_of_loans=5, loans_rounded=50), dict(percent_of_loans=9, loans_rounded=100)]},
], ids=["small group", "total gives 49", "counts miss the total", "two slices 40 apart"])
def test_a_combination_that_isolates_a_small_group_stops_the_report(report):
    with pytest.raises(ValueError, match="fewer than") as error:
        concentration.combine(report)
    assert not any(c.isdigit() for c in str(error.value))


def test_every_table_is_combined_with_every_other(monkeypatch):
    seen = set()
    original = concentration.overlap
    monkeypatch.setattr(concentration, "overlap", lambda a, b, total: seen.add((a, b)) or original(a, b, total))
    concentration.combine(tables(state=[600, 400], make=[700, 300], original_amount=[800, 200], model_year=[900, 100]))
    exact = {name: concentration.margins(rows, 1000) for name, rows in dict(s=[600, 400], m=[700, 300], a=[800, 200], y=[900, 100]).items()}
    names = list(exact)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            assert {(a, b) for a in exact[first] for b in exact[second]} <= seen


def test_a_report_without_model_years_is_complete():
    rows = {key: loan._replace(year=2018) for key, loan in pool().items()}
    report = full(ten(rows))
    assert report["dimensions"]["model_year"] is None
    assert all(report["dimensions"][name] for name in ("state", "make", "original_amount"))
    concentration.validate(report)
    concentration.combine(report)


def test_audit_needs_the_whole_pool_of_each_month():
    with pytest.raises(ValueError):
        concentration.audit([entry("group", range(100))])


def test_every_published_number_is_audited(monkeypatch):
    seen = []
    monkeypatch.setattr(concentration, "audit", seen.extend)
    report = build(ten(pool()))
    own = Counter((v.month, v.name) for v in seen if v.own)
    assert max(own.values()) == 1
    for name, rows in report["dimensions"].items():
        assert all(own[("2026-10", f"{name}: {row['group']}")] for row in rows)
    for month in MONTHS:
        for name in ("state", "make"):
            assert own[(month, f"{name}: top 5")]
            assert sum(m == month and n.startswith(name + ": ") and "top" not in n for m, n in own) >= 6
        assert own[(month, "make: top 10")]
        assert sum(v.month == month and not v.own for v in seen) >= 2
    assert {n for m, n in own if n.startswith("largest")} == {"largest 5%", "largest 10%"}


def test_audit_runs_on_the_loans_behind_each_number(monkeypatch):
    """A wrong grouping rule must be caught by the audit and not only by the rule itself."""
    rows = pool() | many("small", 30, "WY")
    build(ten(rows | many("second", 30, "VT")))
    monkeypatch.setattr(concentration, "named", lambda table: {k for row in table.values() for k in row})
    with pytest.raises(ValueError, match="fewer than"):
        build(ten(rows))


def test_a_thin_amount_band_stops_the_report():
    with pytest.raises(ValueError, match="fewer than"):
        build(ten(pool() | many("x", 1000, amount=21000) | {}) [:-1] + [(MONTHS[-1], {k: v for k, v in pool().items() if v.amount != 12000} | many("y", 49, amount=12000))])


def test_a_large_group_that_shrinks_in_one_month_joins_other_in_all():
    months = ten(pool() | many("wy", 80, "WY") | many("vt", 200, "VT"))
    months[4] = (months[4][0], {k: v for k, v in months[4][1].items() if not k.startswith("loan-wy-") or k < "loan-wy-00049"})
    assert "WY" not in {row["group"] for row in build(months)["dimensions"]["state"]}


# Schema and writing

def full(months=None):
    months = months or ten(pool())
    return concentration.complete(build(months), "a" * 64, "b" * 64)


def test_schema_accepts_the_report():
    concentration.validate(full())


def mutate(path, value):
    report = json.loads(json.dumps(full()))
    *parents, last = path
    node = report
    for key in parents:
        node = node[key]
    if value is KeyError:
        del node[last]
    else:
        node[last] = value
    return report


@pytest.mark.parametrize("path, value", [
    (("loans",), []), (("hhi_exact",), {}), (("minimum_loans",), KeyError), (("minimum_loans",), 10), (("active_loans",), 12.5),
    (("dimensions", "credit_score"), []), (("dimensions", "state", 0, "asset"), "x"), (("dimensions", "state", 0, "share_percent"), 13.45),
    (("dimensions", "state", 0, "share_percent"), 101.0), (("dimensions", "state", 0, "share_percent"), True), (("dimensions", "state", 0, "share_percent"), "13.4"),
    (("dimensions", "state", 0, "loans_rounded"), 780), (("dimensions", "state", 0, "loans_rounded"), 0), (("dimensions", "state", 0, "group"), "Texas"),
    (("dimensions", "make", 0, "group"), "Mercedes-Benz"), (("dimensions", "original_amount", 0, "group"), "21,345"), (("dimensions", "model_year", 1, "group"), "2014 only"),
    (("dimensions", "state", 1, "group"), "TX"), (("series", "original_amount"), []), (("series", "state", 0, "loans_rounded"), 100), (("series", "state", 0, "members"), ["TX"]),
    (("series", "state", 0, "hhi"), 619.4), (("series", "state", 0, "month"), "2026-02"), (("series", "state", 9), KeyError),
    (("largest_loans", 0, "cutoff"), 30000), (("largest_loans", 0, "percent_of_loans"), 2), (("notes", 0), "loan-TX0-00001"), (("source_manifest_sha256",), "data/raw/x")])
def test_schema_rejects_everything_else(path, value):
    with pytest.raises(ValueError, match="fixed schema"):
        concentration.validate(mutate(path, value))


@pytest.mark.parametrize("row", [0, 2])
@pytest.mark.parametrize("missing", ["loans_rounded", "share_percent"])
def test_schema_rejects_half_a_largest_loans_row(row, missing):
    report = full()
    report["largest_loans"][row] = {"percent_of_loans": concentration.SLICES[row], "loans_rounded": 50, "share_percent": 1.0, missing: None}
    with pytest.raises(ValueError, match="fixed schema"):
        concentration.validate(report)


def test_schema_accepts_complete_and_withheld_metrics():
    report = full()
    report["largest_loans"][0].update(loans_rounded=None, share_percent=None)
    report["largest_loans"][2].update(loans_rounded=50, share_percent=1.0)
    report["series"]["state"][0].update(top5_percent=None, top10_percent=None)
    concentration.validate(report)


def test_loan_numbers_are_searched_in_the_final_bytes():
    content = concentration.encode(full())
    concentration.search(content, {"loan-TX0-00001"})
    for planted in ("TX", "FORD-1"):
        with pytest.raises(ValueError) as error:
            concentration.search(content + b"FORD-1", {"loan-TX0-00001", planted})
        assert planted not in str(error.value)


@pytest.fixture
def sources(tmp_path, monkeypatch):
    """Ten invented months behind the file reader, and the matching stage 3A totals."""
    months = ten(pool())
    published = {"pool": "Bridgecrest 2024-1", "currency": "USD", "source_manifest_sha256": concentration.digest(concentration.MANIFEST),
                 "monthly": [dict(month=m, active_loans=n, active_balance=b) for m, (n, b) in totals(months).items()]}
    path = tmp_path / "portfolio-auto.json"
    path.write_text(json.dumps(published))
    monkeypatch.setattr(concentration, "PORTFOLIO", path)
    monkeypatch.setattr(concentration, "REPORT", tmp_path / "out.json")
    monkeypatch.setattr(concentration, "obtain", lambda folder, source, download: source["month"])
    monkeypatch.setattr(concentration, "read", lambda month, end: (dict(months)[month], set(dict(months)[month]) | {"loan-closed"}))
    return months, published, path


def test_run_writes_the_same_bytes_twice(sources, capsys):
    concentration.main([])
    first = concentration.REPORT.read_bytes()
    concentration.main([])
    assert concentration.REPORT.read_bytes() == first
    concentration.main(["--check"])
    out = capsys.readouterr()
    assert "loan-" not in out.out + out.err + first.decode()
    concentration.validate(json.loads(first))


def test_check_detects_a_changed_report(sources):
    concentration.main([])
    concentration.REPORT.write_bytes(concentration.REPORT.read_bytes() + b" ")
    with pytest.raises(SystemExit, match="differs"):
        concentration.main(["--check"])


@pytest.mark.parametrize("break_it", ["loans", "balance", "manifest", "month", "audit", "schema", "combination", "number"])
def test_nothing_is_written_when_a_check_fails(sources, monkeypatch, break_it):
    months, published, path = sources
    if break_it in ("loans", "balance"):
        published["monthly"][3]["active_" + break_it] += 1
    if break_it == "manifest":
        published["source_manifest_sha256"] = "0" * 64
    if break_it == "month":
        published["monthly"].pop()
    path.write_text(json.dumps(published))
    if break_it == "audit":
        months[2][1].update(many("thin", 1, "WY"))
        published["monthly"][2] = dict(month=MONTHS[2], **dict(zip(("active_loans", "active_balance"), totals(months)[MONTHS[2]])))
        path.write_text(json.dumps(published))
        monkeypatch.setattr(concentration, "named", lambda table: {"TX", "FL", "GA", "CA", "NC", "OH"} | {k for r in table.values() for k in r if k.startswith("MAKE") or k == "FORD"})
    if break_it == "schema":
        original = concentration.complete
        monkeypatch.setattr(concentration, "complete", lambda *a: {**original(*a), "raw": 1})
    if break_it == "combination":
        original = concentration.complete

        def rounded_away(*a):
            report = original(*a)
            report["dimensions"]["make"][0]["loans_rounded"] += 500
            return report
        monkeypatch.setattr(concentration, "complete", rounded_away)
    if break_it == "number":
        monkeypatch.setattr(concentration, "read", lambda month, end: (dict(months)[month], {"MAKE A"}))
    with pytest.raises(ValueError) as error:
        concentration.main([])
    assert not concentration.REPORT.exists()
    assert "loan-" not in str(error.value)


# Published report

@pytest.fixture(scope="module")
def saved():
    return json.loads(REPORT.read_bytes())


def test_saved_report_keeps_the_schema_and_encoding(saved):
    concentration.validate(saved)
    assert concentration.encode(saved) == REPORT.read_bytes()


def test_saved_report_agrees_with_the_portfolio_report(saved):
    path = Path("reports/portfolio-auto.json")
    october = json.loads(path.read_bytes())["monthly"][-1]
    assert saved["portfolio_report_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert (saved["active_loans"], saved["active_balance"]) == (october["active_loans"], october["active_balance"])


def test_saved_counts_isolate_no_small_group(saved):
    concentration.combine(saved)


def test_saved_tables_and_series_agree(saved):
    for rows in saved["dimensions"].values():
        assert abs(sum(row["share_percent"] for row in rows) - 100) <= .05 * len(rows)
        assert abs(sum(row["loans_rounded"] for row in rows) - saved["active_loans"]) <= 25 * len(rows)
    for name in ("state", "make"):
        rows = [row for row in saved["dimensions"][name] if row["group"] != "Other"]
        last = saved["series"][name][-1]
        assert abs(sum(row["share_percent"] for row in rows[:5]) - last["top5_percent"]) <= .3
        assert abs(sum(row["share_percent"] for row in rows[:10]) - last["top10_percent"]) <= .55
        assert abs(sum(row["share_percent"] ** 2 for row in saved["dimensions"][name]) - last["hhi"]) <= 11
