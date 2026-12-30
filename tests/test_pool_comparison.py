"""Invented certificates only. The one test on the real archive runs only if AEGIS_POOL_ARCHIVE names its folder."""
import copy
import hashlib
import json
import os
import re
import shutil
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path("benchmarks").resolve()))
import pool_comparison as comparison
import pool_comparison_source as source
import test_pool_comparison_source as certificates

REPORT = Path("reports/pool-comparison.json")
DOCUMENT = Path("docs/pool-comparison.md")
SECTIONS = ("pool_balance", "delinquency", "gross_charge_offs")
PARTS = ("days_61_90", "days_91_120")
# The texts Koray Aydin approved on 2026-12-29. The runner has its own copy, so a change on either side fails here.
APPROVED = {
    "servicing_policy": "The servicer says it modified its written servicing policy in January 2024 and July 2024. It states that this \u201cdid not result in any material modifications to the servicer’s servicing practices\u201d and does not say what was changed. These dates are pool ages 1 and 7 for Bridgecrest 2024-1, age 1 for Bridgecrest 2024-3, and before the cutoff of Bridgecrest 2025-1. The same contract terms do not show the same servicing. Differences can reflect servicing as well as payment behavior.",
    "extension_limits": "The prospectuses of Bridgecrest 2024-1 and 2024-3 state numeric limits on payment extensions. The Bridgecrest 2025-1 prospectus does not. An extension can take a receivable out of a delinquency group, so lower delinquency does not by itself show better payment. The certificates also report monthly extension totals. This report does not use them.",
    "gross_charge_offs": "Servicer-reported gross charge-offs for the calendar month, before recoveries. Whether reversed charge-offs are already deducted could not be verified for these months. The pools share contractual charge-off terms, but no document shows that the servicer applied them in the same way over time. The servicer modified its written policy in January 2024 and July 2024 without saying what was changed. Read each pool on its own.",
    "remaining_balance": "The balance falls through payments, charge-offs, repurchases and removals that the certificates call \u201cCollateral Takeout & Unwinds\u201d. Over pool ages 1 to 23 these removals equal 1.2%, 0.7% and 0.9% of the original balance of Bridgecrest 2024-1, 2024-3 and 2025-1. No document reviewed explains them. A lower share does not show faster repayment.",
    "pool_age": "Pool age counts months since the cutoff date. It is not the age of the loans. Bridgecrest 2024-1 and 2025-1 start in January, one year apart. Bridgecrest 2024-3 starts in July. Effects of pool age cannot be separated from season or calendar period.",
    "receivable_counts": "Counts are receivables as reported by the servicer. They were not verified as distinct loans or people. A measure is withheld for all three pools if any pool has fewer than 100 receivables in that group and month. Exact figures are public in the SEC filings.",
    "rounding": "Shares use unrounded values. Rounded parts need not add up to a rounded total."}
PLACES = {"servicing_policy": "delinquency", "extension_limits": "delinquency", "gross_charge_offs": "gross_charge_offs",
          "remaining_balance": "pool_balance", "pool_age": None, "receivable_counts": None, "rounding": None}

# The real names, cutoffs and months with invented trusts, balances and counts.
POOLS = tuple(p._replace(trust=f"Example Lending Trust {p.name}", original_balance=Decimal(balance), original_receivable_count=count)
              for p, balance, count in zip(source.POOLS, ("180000000.00", "200000000.40", "190000000.80"), (9000, 10000, 9500)))
OVERLAP = [18, 19, 20, 21]  # pool ages at which an earlier report has exact counts
REAL_EARLIER = getattr(comparison, "earlier", None)
REAL_TOTAL = getattr(comparison, "sponsor_total", None)
TAKEOUT = {"2024-1": Decimal("1.0"), "2024-3": Decimal("0.9"), "2025-1": Decimal("1.0")}


def flows(pool, age):
    """Counts of lines 2, 3, 5, 6, 8 and of the three buckets. The first months are thin, as in a young pool."""
    more = POOLS.index(pool) * 7
    late, loss = {1: ((30, 0), 10), 2: ((120, 20), 60), 3: ((200, 40), 110), 4: ((250, 70), 120)}.get(age, ((300 + age, 150 + age), 110 + age))
    return (0, 60 if age < 3 else 0, 60 + more + (300 if age < 3 else 0), 1, loss), (400 + 3 * age + more, late[0] + more, late[1])


def series(pool):
    """Printed values of every month of one invented pool: line number -> (amount, count)."""
    balance, count, months = pool.original_balance, pool.original_receivable_count, {}
    for age, month in enumerate(source.expected(pool), 1):
        moves, buckets = flows(pool, age)
        lines = {1: (balance, count)}
        for i, (line, n) in enumerate(zip((2, 3, 5, 6, 8), moves)):
            lines[line] = (Decimal(n) * (15000 + 111 * i) + Decimal(n % 7) / 100 + (1_000_000 if line == 5 else 0), n)
        balance += lines[2][0] - sum(lines[n][0] for n in (3, 5, 6, 8))
        count += lines[2][1] - sum(lines[n][1] for n in (3, 5, 6, 8))
        lines[9] = (balance, count)
        lines |= {line: (Decimal(n) * (16000 + 77 * i) + Decimal(n % 9) / 100, n) for i, (line, n) in enumerate(zip((51, 52, 53), buckets))}
        lines[54] = tuple(sum(lines[line][unit] for line in (51, 52, 53)) for unit in (0, 1))
        months[month] = {line: (f"{a:,.2f}", f"{n:,}") for line, (a, n) in lines.items()}
        months[month] |= {14: (f"{pool.original_balance:,.2f}", None), 15: (f"{comparison.half_up(balance * 100, pool.original_balance, '0.01'):.2f}", None)}
    return months


def build(folder, values=None):
    """An archive with all 87 invented certificates. values: (pool name, age) -> changed printed lines. Returns the manifest hash."""
    rows = []
    for pool in POOLS:
        for age, month in enumerate(source.expected(pool), 1):
            content = certificates.certificate(pool, month, values=(values or {}).get((pool.name, age))).encode()
            row = certificates.entry(pool, month) | {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
            path = folder / row["file"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            rows.append(row)
    content = json.dumps({"documents": rows}).encode()
    (folder / source.MANIFEST).write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def invented_total():
    """What an earlier study of the invented 2024-3 could state: 7 receivables of age 20 and 4 of age 21 had no usable later record."""
    first, second = line("2024-3", 20, 9)[1] - 7, line("2024-3", 21, 9)[1] - 4
    return comparison.Total("2024-3", (20, 21), rows=first + second, assets=first)


@pytest.fixture(scope="module", autouse=True)
def invented(tmp_path_factory):
    """Every test sees the invented pools, one sound archive and a report path outside the repository."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(certificates, "series", series)
        patch.setattr(certificates, "POOLS", POOLS)
        patch.setattr(comparison, "POOLS", POOLS)
        patch.setattr(comparison, "TAKEOUT", TAKEOUT)
        patch.setattr(comparison, "earlier", lambda: ({}, OVERLAP))  # the real counts do not fit the invented pools
        patch.setattr(comparison, "sponsor_total", invented_total)
        folder = tmp_path_factory.mktemp("private-archive")
        patch.setattr(comparison, "APPROVED_MANIFEST", build(folder))
        patch.setattr(comparison, "REPORT", tmp_path_factory.mktemp("reports") / "pool-comparison.json")
        yield folder


@pytest.fixture(scope="module")
def records(invented):
    return comparison.load(invented)


@pytest.fixture
def exact(records):
    return comparison.measures(records)


@pytest.fixture
def room(records):
    return comparison.exchange(records)


@pytest.fixture
def report(exact):
    return comparison.build(exact)


def row(report, section, pool, age):
    """One month of one pool in one section."""
    return next(p for p in report[section]["pools"] if p["pool"] == "Bridgecrest " + pool)["months"][age - 1]


def line(pool, age, number):
    """The printed (amount, count) of an invented certificate as numbers."""
    a, n = series(next(p for p in POOLS if p.name == pool))[source.expected(next(p for p in POOLS if p.name == pool))[age - 1]][number]
    return Decimal(a.replace(",", "")), n and int(n.replace(",", ""))


def title(group):
    return {"days_31_60": "31-60 days", "days_61_90": "61-90 days", "days_91_120": "91-120 days", "days_61_plus": "61+ days"}.get(group, group.replace("_", " "))


def refused(words, function, *arguments):
    """The refusal holds fixed words, pool names, ages and months only."""
    with pytest.raises(source.Refusal, match=re.escape(words)) as stop:
        function(*arguments)
    names = r"\b(?:2024-1|2024-3|2025-1)\b|\b20\d\d-\d\d\b|\bage \d+\b|\bline \d+\b|\b(?:31-60|61-90|91-120|61\+) days"
    assert not re.search(r"\d|[$\\/]", re.sub(names, "", str(stop.value))), stop.value


# Metrics

@pytest.mark.parametrize("pool", [p.name for p in POOLS])
@pytest.mark.parametrize("age", [1, 5, 12, 23])
def test_each_measure_has_its_own_lines_and_denominator(pool, age, exact):
    month, value = exact[pool][age], lambda n: line(pool, age, n)
    closing, opening, original = value(9)[0], value(1)[0], value(14)[0]
    assert month["pool"] == (*value(9), original)
    assert month["days_31_60"] == (*value(51), closing)
    assert month["days_61_90"] == (*value(52), closing)
    assert month["days_91_120"] == (*value(53), closing)
    assert month["days_61_plus"] == (value(52)[0] + value(53)[0], value(52)[1] + value(53)[1], closing)
    assert month["gross_charge_offs"] == (*value(8), opening) and opening != closing


def test_published_numbers_of_one_month_by_hand(report):
    """2024-1 at age 5, worked out on paper from flows()."""
    # Closing: 180,000,000.00 less four and a half months of flows, checked against the certificate and not against the runner.
    balance, count = line("2024-1", 5, 9)
    assert row(report, "pool_balance", "2024-1", 5) == {
        "pool_age": 5, "month": "2024-05", "balance_usd_millions": float(round(balance / 10 ** 6, 1)),
        "remaining_share_percent": float(round(balance / Decimal(1800000), 1)), "receivables": 50 * round(count / 50)}
    # 415 receivables of 16,000 and one cent each modulo nine; 305 of 16,077; 155 of 16,154.
    late = row(report, "delinquency", "2024-1", 5)
    assert [late[g]["receivables"] for g in ("days_31_60", *PARTS, "days_61_plus")] == [400, 300, 150, 450]
    assert [late[g]["balance_usd_millions"] for g in ("days_31_60", *PARTS, "days_61_plus")] == [6.6, 4.9, 2.5, 7.4]
    # 115 charge-offs of 15,444
    assert row(report, "gross_charge_offs", "2024-1", 5)["amount_usd_millions"] == 1.8


def test_61_plus_is_rounded_after_adding(exact):
    month = dict(exact["2024-1"][5])
    base = Decimal(100_000_000)
    month |= {"days_61_90": comparison.Part(Decimal(5_040_000), 120, base), "days_91_120": comparison.Part(Decimal(5_040_000), 120, base),
              "days_61_plus": comparison.Part(Decimal(10_080_000), 240, base)}
    exact["2024-1"][5] = month
    late = row(comparison.build(exact), "delinquency", "2024-1", 5)
    assert [late[g] for g in (*PARTS, "days_61_plus")] == [
        {"balance_usd_millions": 5.0, "share_percent": 5.0, "receivables": 100}] * 2 + [
        {"balance_usd_millions": 10.1, "share_percent": 10.1, "receivables": 250}]


def test_a_pool_without_a_balance_stops(records):
    changed = copy.deepcopy(records)
    month = changed["2024-3"]["2025-01"]
    month["closing_balance"] = month["closing_balance"]._replace(value=Decimal(0))
    refused("2024-3 2025-01: balance is zero", comparison.measures, changed)


# Pool age and timing

def test_only_pool_ages_1_to_23_enter_in_the_agreed_months(exact, report):
    first_last = {"2024-1": ("2024-01", "2025-11"), "2024-3": ("2024-07", "2026-05"), "2025-1": ("2025-01", "2026-11")}
    assert {pool: list(months) for pool, months in exact.items()} == {pool: list(range(1, 24)) for pool in first_last}
    for section in SECTIONS:
        for pool in report[section]["pools"]:
            months = [m["month"] for m in pool["months"]]
            assert (months[0], months[-1]) == first_last[pool["pool"].removeprefix("Bridgecrest ")] and len(months) == 23
    assert "2026-12" not in json.dumps(report)


@pytest.mark.parametrize("pool, month, age", [(POOLS[0], "2023-12", 0), (POOLS[0], "2024-01", 1), (POOLS[0], "2025-11", 23), (POOLS[0], "2025-12", 24),
                                              (POOLS[1], "2024-06", 0), (POOLS[1], "2024-07", 1), (POOLS[1], "2026-05", 23), (POOLS[1], "2026-06", 24),
                                              (POOLS[2], "2024-12", 0), (POOLS[2], "2025-01", 1), (POOLS[2], "2026-11", 23), (POOLS[2], "2026-12", 24)])
def test_pool_age_is_the_number_of_months_since_the_cutoff(pool, month, age):
    assert comparison.pool_age(pool, month) == age and (age in comparison.AGES) == (1 <= age <= 23)


@pytest.mark.parametrize("change", [lambda r: r["2025-1"].pop("2026-11"), lambda r: r["2024-3"].pop("2025-01")])
def test_a_missing_month_stops(change, records):
    changed = {pool: dict(months) for pool, months in records.items()}
    change(changed)
    refused("pool ages are not complete", comparison.measures, changed)


def test_the_printed_period_number_must_be_the_pool_age(records):
    changed = copy.deepcopy(records)
    month = changed["2024-1"]["2024-05"]
    month["period_number"] = month["period_number"]._replace(value=6)
    refused("2024-1 2024-05: period number", comparison.measures, changed)


def test_month_end_and_calendar_month_measures_stay_apart(report):
    assert report["pool_balance"]["basis"] == report["delinquency"]["basis"] == "Last day of the collection period"
    assert report["gross_charge_offs"]["basis"] == "Calendar month of the collection period"
    assert set(row(report, "delinquency", "2024-1", 9)) == {"pool_age", "month", "days_31_60", *PARTS, "days_61_plus"}
    assert set(row(report, "gross_charge_offs", "2024-1", 9)) == {"pool_age", "month", "amount_usd_millions", "share_of_opening_balance_percent"}


# Rounding

@pytest.mark.parametrize("value, step, result", [(124, 50, 100), (125, 50, 150), (174, 50, 150), (175, 50, 200), (100, 50, 100),
                                                 ("1049999.99", 100000, 1000000), ("1050000", 100000, 1100000), ("0.05", "0.1", "0.1"),
                                                 ("0.0499999999999999999999999999999999", "0.1", "0"), ("2.25", "0.1", "2.3"), ("2.35", "0.1", "2.4")])
def test_ties_round_up(value, step, result):
    assert comparison.half_up(Decimal(value), 1, step) == Decimal(result)


def test_a_share_just_under_a_tie_is_not_pushed_over_it():
    """The quotient has more digits than a Decimal division keeps."""
    top = 5 * 10 ** 38 - 1
    assert comparison.half_up(top, 10 ** 40, "0.1") == 0 and comparison.half_up(top + 1, 10 ** 40, "0.1") == Decimal("0.1")


# Withholding

HIDDEN = {"days_61_90": [1, 2, 3, 4], "days_91_120": [1, 2, 3, 4], "days_61_plus": [1], "gross_charge_offs": [1, 2],
          "pool_receivables": [18, 19, 20, 21]}


def test_the_approved_months_are_withheld_in_every_pool(exact, report):
    small = {group: ages for group, ages in HIDDEN.items() if group != "pool_receivables"}
    assert comparison.withheld(exact) == small and comparison.WITHHELD == HIDDEN == report["withheld"]
    for pool in ("2024-1", "2024-3", "2025-1"):
        for age in range(1, 24):
            late, loss = row(report, "delinquency", pool, age), row(report, "gross_charge_offs", pool, age)
            for group in (*PARTS, "days_61_plus"):
                assert (late[group] is None) == (age in HIDDEN[group])
            assert late["days_31_60"] is not None
            balance = row(report, "pool_balance", pool, age)
            assert [k for k, v in balance.items() if v is None] == (["receivables"] if age in HIDDEN["pool_receivables"] else [])
            assert ({loss["amount_usd_millions"], loss["share_of_opening_balance_percent"]} == {None}) == (age in (1, 2))
            assert (None in loss.values()) == (age in (1, 2))


@pytest.mark.parametrize("count, small", [(0, True), (49, True), (50, True), (51, True), (99, True), (100, False), (101, False)])
@pytest.mark.parametrize("pool", [p.name for p in POOLS])
@pytest.mark.parametrize("group", ["pool", "days_31_60", "days_61_90", "days_91_120", "days_61_plus", "gross_charge_offs"])
def test_one_pool_under_100_receivables_withholds_the_group_everywhere(count, small, pool, group, exact):
    exact[pool][12][group] = exact[pool][12][group]._replace(receivables=count)
    hidden = comparison.withheld(exact)
    assert (12 in hidden.get(group, [])) == small
    if small:
        first = PARTS[0] if group in (*PARTS, "days_61_plus") else group  # its counterpart is named first
        refused(f"age 12 {title(first)}: withheld months differ from the approved list", comparison.build, exact)
    else:
        comparison.build(exact)


@pytest.mark.parametrize("small, other", [PARTS, PARTS[::-1]])
def test_the_two_parts_of_61_plus_are_withheld_together(small, other, exact):
    exact["2025-1"][9][small] = exact["2025-1"][9][small]._replace(receivables=99)
    hidden = comparison.withheld(exact)
    assert 9 in hidden[small] and 9 in hidden[other] and 9 not in hidden["days_61_plus"]


def test_a_month_that_no_longer_needs_withholding_also_stops(exact):
    """The list is fixed. New data has to be looked at, in both directions."""
    for pool in exact:
        exact[pool][2]["gross_charge_offs"] = exact[pool][2]["gross_charge_offs"]._replace(receivables=100)
    refused("age 2 gross charge offs", comparison.build, exact)


# Audit

def bare(n, average=16000):
    return comparison.Part(Decimal(n * average), n, Decimal(0))


def change(exact, pool, age, **groups):
    """One month with other counts. Amounts follow at USD 16,000 each and the denominators stay."""
    month = exact[pool][age]
    exact[pool][age] = month | {g: bare(n)._replace(base=month[g].base) for g, n in groups.items()}
    add_line_54(exact[pool][age])


def add_line_54(month):
    """The certificate of an invented history adds up too."""
    month["line_54"] = month["line_54"]._replace(**{unit: sum(getattr(month[g], unit) for g in ("days_31_60", *PARTS)) for unit in ("amount", "receivables")})


def test_the_audit_passes_and_covers_every_withheld_group(exact, room, report):
    covered = comparison.audit(exact, room, report)
    assert sorted(covered) == sorted((pool, age, group) for pool in exact for group, ages in HIDDEN.items() if group != "pool_receivables" for age in ages)


def test_every_withheld_group_has_two_alternatives_with_the_same_report(exact, room, report):
    """What proves that a value cannot be derived is a second complete set of values with the same report, not a wide bound."""
    shown = comparison.encode(report)
    for pool in exact:
        for group, ages in HIDDEN.items():
            for age in ages if group != "pool_receivables" else ():
                low, high = comparison.alternatives(exact, pool, age, group)
                few, many = low[pool][age][group], high[pool][age][group]
                assert few.receivables == 0 and many.receivables >= 100 and many.amount - few.amount >= 1_000_000
                for world in (low, high):
                    assert comparison.encode(comparison.build(world)) == shown
                    comparison.consistent(exact, room, world)


def test_an_alternative_differs_in_withheld_groups_only(exact):
    """So pool counts, totals and every value that an earlier report could state stay as they are."""
    for group, age in (("days_61_plus", 1), ("days_91_120", 3), ("gross_charge_offs", 2)):
        for world in comparison.alternatives(exact, "2024-3", age, group):
            for pool in exact:
                for other, month in exact[pool].items():
                    for name, part in month.items():
                        assert world[pool][other][name] == part or other == age and age in HIDDEN["days_61_plus" if name == "line_54" else name]


def test_the_rule_for_withholding_itself_does_not_give_a_pool_away(exact):
    """A reader knows that some pool is below 100. In the alternative with a large group it is another pool."""
    for group, age in (("days_61_plus", 1), ("gross_charge_offs", 1)):
        for pool in exact:
            for other in exact:  # only this pool is small
                own, rest = bare(20)._replace(base=exact[other][age][group].base), bare(150)._replace(base=exact[other][age][group].base)
                exact[other][age][group] = own if other == pool else rest
            _, high = comparison.alternatives(exact, pool, age, group)
            assert high[pool][age][group].receivables >= 100 and any(high[p][age][group].receivables < 100 for p in exact if p != pool)


# Counterexamples to the assumptions of the first audit. Each history is possible, so none may stop the audit or count as a bound.

def test_31_to_60_days_can_become_91_to_120_days_in_one_month():
    """No payment for a month of 31 days: 60 days past due become 91. 30 days become 61. With 28 to 30 days this does not happen."""
    def after(days, past_due):
        return past_due + days
    assert 31 <= 60 <= 60 and 91 <= after(31, 60) <= 120 and 61 <= after(31, 30) <= 90 and after(31, 90) > 120
    assert all(after(days, 60) <= 90 and after(days, 30) <= 60 for days in (28, 29, 30))
    ends = [certificates.source.expected(p)[:23] for p in POOLS]
    from calendar import monthrange
    long = [sum(monthrange(*map(int, m.split("-")))[1] == 31 for m in months) for months in ends]
    assert min(long) >= 13  # more than half of the compared months


def test_an_earlier_report_shows_jumps_over_one_group():
    """Bridgecrest 2024-1, January to October 2026: some loans fell two or more groups behind within one month."""
    moves = json.loads(Path("reports/portfolio-auto.json").read_bytes())["transitions"]
    assert moves["0"]["shares"]["percent"]["two_or_more_worse"] > 0 and moves["1-30"]["shares"]["percent"]["two_or_more_worse"] > 0


def test_more_receivables_at_91_to_120_days_than_were_31_days_late_before(exact, room):
    """Extensions taken back, reversed payments and long months: 91-120 at age 5 exceeds everything that was 61 days late at age 4."""
    for pool in exact:
        change(exact, pool, 4, days_61_90=60, days_91_120=60, days_61_plus=120)
        change(exact, pool, 5, days_61_90=150, days_91_120=900, days_61_plus=1050)
    assert comparison.audit(exact, room, comparison.build(exact))


def test_a_group_balance_that_grows_faster_than_its_receivables(exact, room):
    """Capitalized interest and reversed payments can raise a balance."""
    for pool in exact:
        month = exact[pool][3]
        plus = month["days_61_plus"]
        second, third = month["days_61_90"], month["days_91_120"]
        exact[pool][3] = month | {"days_61_90": second._replace(amount=second.amount * 3), "days_91_120": third._replace(amount=third.amount * 3),
                                  "days_61_plus": plus._replace(amount=second.amount * 3 + third.amount * 3)}
        add_line_54(exact[pool][3])
    assert comparison.audit(exact, room, comparison.build(exact))


def test_charge_offs_above_the_fall_of_the_pool(tmp_path, monkeypatch):
    """Receivables pledged in the month refill the pool, so its fall is no upper bound of its charge-offs."""
    pool = POOLS[0]
    real = flows

    def refilled(p, age):
        moves, buckets = real(p, age)
        return ((5000, *moves[1:]), buckets) if p == pool and age == 2 else (moves, buckets)
    monkeypatch.setattr(sys.modules[__name__], "flows", refilled)
    monkeypatch.setattr(comparison, "APPROVED_MANIFEST", build(tmp_path))
    records = comparison.load(tmp_path)
    exact, room = comparison.measures(records), comparison.exchange(records)
    month = exact[pool.name][2]
    assert month["gross_charge_offs"].amount > month["gross_charge_offs"].base - month["pool"].amount
    published = comparison.build(exact)
    assert "gross_charge_offs" in {group for _, age, group in comparison.audit(exact, room, published) if age == 2}


def test_the_audit_holds_no_bound_from_other_months():
    text = Path(comparison.__file__).read_text(encoding="utf-8")
    assert "def reach" not in text and "caps" not in text and "at most one delinquency group" not in text


def test_without_room_for_other_charge_offs_the_audit_stops(exact, room, report):
    """Charge-offs are exchanged against principal collections of the same month. Without these there is no alternative."""
    amount, count = room["2025-1"][2]
    for small in ((Decimal(1_000_000), count), (amount, 99)):
        room["2025-1"][2] = small
        refused("2025-1 age 2 gross charge offs: no alternative shows that the group cannot be derived", comparison.audit, exact, room, report)


def test_without_room_for_other_late_receivables_the_audit_stops(exact, room):
    for pool in exact:
        n = exact[pool][1]["pool"].receivables - 300
        exact[pool][1]["days_31_60"] = exact[pool][1]["pool"]._replace(receivables=n, amount=exact[pool][1]["pool"].amount - 1_000_000, base=exact[pool][1]["pool"].amount)
        add_line_54(exact[pool][1])
    refused("age 1 61-90 days: no alternative", comparison.audit, exact, room, comparison.build(exact))


@pytest.mark.parametrize("breaks", [
    lambda m: {"days_61_90": m["days_61_90"]._replace(receivables=m["days_61_90"].receivables + 1)},
    lambda m: {"days_61_90": bare(-1), "days_61_plus": m["days_91_120"]._replace(receivables=m["days_91_120"].receivables - 1, amount=m["days_91_120"].amount - 16000)},
    lambda m: {"days_61_plus": m["days_61_plus"]._replace(amount=m["days_61_plus"].amount + 1)},
    lambda m: {"days_61_90": bare(0)._replace(amount=Decimal(5)), "days_91_120": m["days_61_plus"]._replace(amount=m["days_61_plus"].amount - 5)},
    lambda m: {"days_31_60": m["days_31_60"]._replace(amount=m["days_31_60"].amount + 1)},
    lambda m: {"gross_charge_offs": m["gross_charge_offs"]._replace(receivables=10 ** 6)},
    lambda m: {"gross_charge_offs": m["gross_charge_offs"]._replace(amount=Decimal(10 ** 9))}])
def test_an_impossible_alternative_is_no_evidence(breaks, exact, room):
    world = {pool: dict(months) for pool, months in exact.items()}
    world["2024-3"][2] = world["2024-3"][2] | breaks(world["2024-3"][2])
    refused("2024-3 age 2: alternative breaks an identity of the certificate", comparison.consistent, exact, room, world)


@pytest.mark.parametrize("low, high", [(0, 99), (100, 300), (40, 139)])
def test_two_alternatives_that_are_too_close_or_on_one_side_stop(low, high, exact, room, report, monkeypatch):
    real = comparison.alternatives

    def narrow(exact, pool, age, group):
        worlds = real(exact, pool, age, group)
        if (age, group) != (1, "gross_charge_offs"):
            return worlds
        for world, n in zip(worlds, (low, high)):
            world[pool][1] = world[pool][1] | {group: world[pool][1][group]._replace(receivables=n, amount=Decimal(n * 20000))}
        return worlds
    monkeypatch.setattr(comparison, "alternatives", narrow)
    refused("2024-1 age 1 gross charge offs: no alternative", comparison.audit, exact, room, report)


def test_an_alternative_with_another_report_is_no_evidence(exact, room, report, monkeypatch):
    """Without a small group in any pool the list of withheld ages would be another one."""
    real = comparison.alternatives

    def all_large(exact, pool, age, group):
        low, high = real(exact, pool, age, group)
        if (age, group) == (1, "gross_charge_offs"):
            for name in high:
                high[name][1] = high[name][1] | {group: high[pool][1][group]._replace(base=exact[name][1][group].base)}
        return low, high
    monkeypatch.setattr(comparison, "alternatives", all_large)
    refused("2024-1 age 1 gross charge offs: no alternative", comparison.audit, exact, room, report)


def test_two_alternatives_with_nearly_the_same_amount_stop(exact, room, report, monkeypatch):
    monkeypatch.setattr(comparison, "NARROW", 10 ** 9)
    refused("no alternative", comparison.audit, exact, room, report)


def test_a_published_part_leaves_no_alternative(exact, room, report):
    """61+ less 61-90 would give the 91-120 group away."""
    for pool in exact:
        row(report, "delinquency", pool, 2)["days_61_90"] = comparison.cell(exact[pool][2]["days_61_90"])
    refused("age 2 61-90 days: published with fewer than the minimum or without its counterpart", comparison.audit, exact, room, report)
    for pool in exact:  # even if the group itself were large enough, the difference is not
        exact[pool][2]["days_61_90"] = exact[pool][2]["days_61_90"]._replace(receivables=127)
    refused("days", comparison.audit, exact, room, report)


@pytest.mark.parametrize("group, section", [("days_61_plus", "delinquency"), ("days_91_120", "delinquency")])
def test_the_audit_checks_the_count_behind_every_published_group(group, section, exact, room, report):
    exact["2024-3"][15][group] = exact["2024-3"][15][group]._replace(receivables=99)
    refused(f"2024-3 age 15 {title(group)}: published with fewer than the minimum", comparison.audit, exact, room, report)


def test_the_audit_checks_the_count_behind_a_published_charge_off(exact, room, report):
    exact["2024-3"][15]["gross_charge_offs"] = exact["2024-3"][15]["gross_charge_offs"]._replace(receivables=99)
    refused("2024-3 age 15 gross charge offs: published with fewer than the minimum", comparison.audit, exact, room, report)


def test_the_receivables_outside_the_late_groups_are_checked(exact, room, report):
    late = row(report, "delinquency", "2024-1", 9)
    late["days_31_60"]["receivables"] = row(report, "pool_balance", "2024-1", 9)["receivables"] - late["days_61_plus"]["receivables"] - 100
    refused("2024-1 age 9: fewer than the minimum may remain outside the published groups", comparison.audit, exact, room, report)


# Line 54 of the certificate: 51 + 52 + 53, amounts and counts apart

@pytest.mark.parametrize("unit, field", [("amount", "amount"), ("count", "receivables")])
def test_a_wrong_line_54_stops_in_every_pool_and_month(unit, field, exact, room):
    """Only line 54 is wrong here, every other line stays sound. Both units are checked on their own."""
    comparison.consistent(exact, room, exact)
    for pool in exact:
        for age in range(1, 24):
            for error in (1, -1):
                month = exact[pool][age]
                true = month["line_54"]
                month["line_54"] = true._replace(**{field: getattr(true, field) + error})
                refused(f"{pool} age {age}: line 54 {unit} is not the sum of its groups", comparison.consistent, exact, room, exact)
                month["line_54"] = true


@pytest.mark.parametrize("field, unit", [("amount", "amount"), ("receivables", "count")])
def test_the_audit_itself_checks_line_54(field, unit, exact, room, report):
    true = exact["2025-1"][13]["line_54"]
    exact["2025-1"][13]["line_54"] = true._replace(**{field: getattr(true, field) + 1})
    refused(f"2025-1 age 13: line 54 {unit} is not the sum of its groups", comparison.audit, exact, room, report)


def test_line_54_is_read_from_the_certificate_and_not_calculated(records):
    changed = copy.deepcopy(records)
    month = changed["2024-1"]["2024-09"]
    month["delinquent_total_amount"] = month["delinquent_total_amount"]._replace(value=Decimal("1.23"))
    month["delinquent_total_receivable_count"] = month["delinquent_total_receivable_count"]._replace(value=4)
    assert comparison.measures(changed)["2024-1"][9]["line_54"][:2] == (Decimal("1.23"), 4)


@pytest.mark.parametrize("pool, age, month", [("2024-1", 9, "2024-09"), ("2024-3", 26, "2026-08"), ("2025-1", 23, "2026-11")])
@pytest.mark.parametrize("unit", ["amount", "count"])
def test_a_certificate_with_a_wrong_line_54_stops_the_report(pool, age, month, unit, tmp_path, saved, capsys, monkeypatch):
    """Also outside the 23 months."""
    amount, count = line(pool, age, 54)
    printed = (f"{amount + (unit == 'amount'):,.2f}", f"{count + (unit == 'count'):,}")
    monkeypatch.setattr(comparison, "APPROVED_MANIFEST", build(tmp_path, {(pool, age): {54: printed}}))
    assert run(tmp_path, capsys, code=1) == f"STOP {pool} {month} {unit} buckets: does not reconcile\n"
    assert saved.read_bytes() == b"earlier report\n"


# All withheld groups at once

def hidden_cells(exact):
    return [(pool, age, group) for pool in exact for group, ages in HIDDEN.items() if group != "pool_receivables" for age in ages]


def test_two_complete_sets_change_every_withheld_group_together(exact, room, report):
    """One group at a time does not show that all of them can differ within one set. These two sets do."""
    shown, worlds = comparison.encode(report), comparison.joint(exact)
    assert len(worlds) == 2 and len(hidden_cells(exact)) == 33
    for world in worlds:
        assert comparison.encode(comparison.build(world)) == shown
        comparison.consistent(exact, room, world)
    for pool, age, group in hidden_cells(exact):
        few, many = sorted((world[pool][age][group] for world in worlds), key=lambda part: part.receivables)
        assert few.receivables < 100 <= many.receivables and many.receivables - few.receivables >= 100 and many.amount - few.amount >= 1_000_000


def test_the_joint_sets_keep_everything_that_is_published_or_stated_earlier(exact):
    for world in comparison.joint(exact):
        for pool in exact:
            for age, month in exact[pool].items():
                for name, part in month.items():
                    assert world[pool][age][name] == part or age in HIDDEN["days_61_plus" if name == "line_54" else name]
                    assert world[pool][age][name].base == part.base
                for unit in (0, 1):  # worked out here and not with consistent()
                    assert sum(world[pool][age][g][unit] for g in ("days_31_60", *PARTS)) == world[pool][age]["line_54"][unit]


@pytest.mark.parametrize("breaks", [
    lambda low, high: high["2024-3"].update({3: low["2024-3"][3]}),  # one pool and month no longer differs
    lambda low, high: high["2024-3"][9].update(days_31_60=bare(500)._replace(base=high["2024-3"][9]["days_31_60"].base)),
    lambda low, high: [world["2024-1"][1].update(gross_charge_offs=world["2024-3"][1]["gross_charge_offs"]._replace(base=world["2024-1"][1]["gross_charge_offs"].base))
                       for world in (low, high)],  # empty in all pools and then large in all, which would not be withheld
    lambda low, high: high["2024-3"][1].update(line_54=high["2024-3"][1]["line_54"]._replace(receivables=1))])
def test_joint_sets_that_do_not_hold_together_stop(breaks, exact, room, report, monkeypatch):
    real = comparison.joint

    def broken(exact):
        low, high = real(exact)
        breaks(low, high)
        return low, high
    monkeypatch.setattr(comparison, "joint", broken)
    refused("no two complete sets change all withheld groups together", comparison.audit, exact, room, report)


# The exact two-month total of an earlier report

@pytest.fixture
def sponsor(tmp_path, monkeypatch):
    """A copy of the real earlier report and its source list. Its SHA-256 is renewed after each change, so no hash can catch it."""
    folder = tmp_path / "reports"
    folder.mkdir()
    listed = tmp_path / "sources.json"
    shutil.copy(comparison.SPONSOR_SOURCES, listed)
    shutil.copytree(REPORT.parent, folder, ignore=shutil.ignore_patterns("evidence", "*.csv"), dirs_exist_ok=True)
    monkeypatch.setattr(comparison, "REPORTS", folder)
    monkeypatch.setattr(comparison, "SPONSOR_SOURCES", listed)
    monkeypatch.setattr(comparison, "sponsor_total", REAL_TOTAL)
    path = folder / "auto-sponsor.json"

    def write(change):
        value = json.loads(path.read_bytes())
        change(value)
        path.write_text(json.dumps(value), encoding="utf-8", newline="\n")
        monkeypatch.setitem(comparison.ASSESSED, path.name, hashlib.sha256(path.read_bytes()).hexdigest())
    write.path, write.listed = path, listed
    return write


def test_the_earlier_total_is_the_one_of_february_and_march_2026(sponsor):
    """rows: receivables with a balance above zero and a usable record two months later, both months added. assets: different ones."""
    entry = json.loads(Path("reports/auto-sponsor.json").read_bytes())["calibration"]["Bridgecrest"]
    assert REAL_TOTAL() == ("2024-3", (20, 21), entry["rows"], entry["assets"]) and entry["donor"] == "Bridgecrest 2024-3"
    assert [comparison.month_at(source.POOLS[1], age) for age in (20, 21)] == ["2026-02", "2026-03"]
    assert REAL_EARLIER()[1] == [18, 19, 20, 21]


@pytest.mark.parametrize("field, value", [("rows", 1), ("rows", 60000), ("rows", 43995), ("rows", 43997), ("rows", 0), ("rows", -43996), ("assets", 1),
                                          ("assets", 43996), ("events", 0), ("donor", "Bridgecrest 2024-1"), ("donor", "Santander Drive 2024-3")])
def test_another_earlier_total_stops_although_its_hash_was_renewed(field, value, sponsor):
    assert REAL_EARLIER()
    sponsor(lambda r: r["calibration"]["Bridgecrest"].update({field: value}))
    refused("the earlier two-month total is not the verified one", REAL_EARLIER)


@pytest.mark.parametrize("change", [
    lambda r: r.pop("calibration"), lambda r: r["calibration"].pop("Bridgecrest"), lambda r: r.pop("manifest_sha256"),
    *(lambda r, k=k: r["calibration"]["Bridgecrest"].pop(k) for k in ("rows", "assets", "events", "donor")),
    *(lambda r, v=v: r["calibration"]["Bridgecrest"].update(rows=v) for v in ("43996", 43996.0, None, True, [43996])),
    lambda r: r.update(calibration=[]), lambda r: r["calibration"].update(Bridgecrest="43996")])
def test_a_missing_or_malformed_earlier_total_stops(change, sponsor):
    sponsor(change)
    refused("the earlier two-month total cannot be read", REAL_EARLIER)


def test_a_stale_missing_or_other_source_list_of_the_earlier_total_stops(sponsor):
    content = sponsor.listed.read_bytes()
    sponsor.listed.write_bytes(content.replace(b"\n", b"\r\n"))  # a checkout with other line ends is no change
    assert REAL_TOTAL()
    sponsor.listed.write_bytes(content.replace(b"2026-02", b"2026-01"))
    refused("the source list of the earlier two-month total does not fit it", REAL_EARLIER)
    sponsor(lambda r: r.update(manifest_sha256=hashlib.sha256(sponsor.listed.read_bytes()).hexdigest()))  # both renewed, other months
    refused("the earlier two-month total is not the verified one", REAL_EARLIER)
    sponsor.listed.unlink()
    refused("the earlier two-month total cannot be read", REAL_EARLIER)


def test_an_unreadable_earlier_total_stops(sponsor):
    sponsor.path.write_bytes(b"{")
    refused("the earlier two-month total cannot be read", REAL_TOTAL)


@pytest.mark.parametrize("change", [lambda t: t._replace(rows=1, assets=1), lambda t: t._replace(rows=t.rows + 12), lambda t: t._replace(rows=60000),
                                    lambda t: t._replace(rows=t.rows * 9 // 10), lambda t: t._replace(assets=t.rows // 2),
                                    lambda t: t._replace(assets=t.rows + 1)])
def test_an_earlier_total_that_the_counts_contradict_stops_the_audit(change, exact, room, report, monkeypatch):
    """Even if somebody renews the hash and the verified numbers: the counts of the certificates decide."""
    total = invented_total()
    comparison.audit(exact, room, report)
    monkeypatch.setattr(comparison, "sponsor_total", lambda: change(total))
    refused("2024-3 age 21: receivable counts do not fit the earlier two-month total", comparison.audit, exact, room, report)


@pytest.mark.parametrize("moves", [(-12, 0), (0, -12), (1000, -1000), (-1000, 1000)])
def test_the_withheld_pool_counts_cannot_leave_the_earlier_total(moves, exact, room):
    """The two counts are never published. Neither one of them nor a shift between them may contradict the earlier total."""
    for age, move in zip((20, 21), moves):
        exact["2024-3"][age]["pool"] = exact["2024-3"][age]["pool"]._replace(receivables=exact["2024-3"][age]["pool"].receivables + move)
    refused("2024-3 age 21: receivable counts do not fit the earlier two-month total", comparison.consistent, exact, room, exact)


@pytest.mark.parametrize("age", [20, 21])
def test_a_count_published_beside_the_earlier_total_stops_the_audit(age, exact, room, report):
    counted(report, "2024-3", age, comparison.receivables(exact["2024-3"][age]["pool"]))
    refused(f"2024-3 age {age}: receivable count is published beside the earlier two-month total", comparison.audit, exact, room, report)


def test_a_contradicted_earlier_total_is_not_verified_and_shows_no_number(invented, saved, capsys, monkeypatch):
    monkeypatch.setattr(comparison, "sponsor_total", lambda: invented_total()._replace(rows=12345))
    for extra in ((), ("--check",)):
        assert run(invented, capsys, *extra, code=1) == "NOT VERIFIED 2024-3 age 21: receivable counts do not fit the earlier two-month total\n"
    assert saved.read_bytes() == b"earlier report\n"


# Changes between months, from the ranges behind the published counts

def counted(report, pool, age, value):
    row(report, "pool_balance", pool, age)["receivables"] = value


@pytest.mark.parametrize("change, stops", [(0, True), (50, True), (100, True), (150, False), (-50, True), (-100, True), (-150, False)])
def test_published_counts_that_allow_a_small_change_stop(change, stops, exact, report):
    """150 apart means 101 to 199 receivables. 100 apart means 51 to 149, so fewer than 100 are possible."""
    before = row(report, "pool_balance", "2024-3", 9)["receivables"]
    counted(report, "2024-3", 10, before - change)
    for age in (*range(1, 9), *range(11, 24)):  # far from both
        counted(report, "2024-3", age, 12000 + 200 * age if age < 9 else before - 200 * (age - 6))
    if stops:
        refused("2024-3 age 10: receivable count may change by fewer than the minimum", comparison.check_changes, exact, report)
    else:
        comparison.check_changes(exact, report)


def test_an_exact_change_of_100_does_not_excuse_a_rounded_one(exact, room):
    """The first audit compared exact counts only. 100 apart exactly can be 100 apart rounded, which allows 51."""
    before = exact["2024-3"][9]["pool"].receivables
    for age, n in ((10, before - 100), *((age, before - 200 * (age - 6)) for age in range(11, 24))):
        exact["2024-3"][age]["pool"] = exact["2024-3"][age]["pool"]._replace(receivables=n)
    refused("2024-3 age 10: receivable count may change", comparison.audit, exact, room, comparison.build(exact))


def test_months_that_are_not_neighbours_are_compared(exact, report):
    """A fall and a rise of 300 leave no change between the outer months."""
    nine = row(report, "pool_balance", "2024-3", 9)["receivables"]
    counted(report, "2024-3", 10, nine - 300)
    counted(report, "2024-3", 11, nine)
    refused("2024-3 age 11: receivable count may change", comparison.check_changes, exact, report)


@pytest.mark.parametrize("age, change", [(10, 99), (10, 1), (10, 0), (10, -99), (19, 99), (20, 0)])
def test_the_exact_change_is_checked_too_also_where_the_count_is_withheld(age, change, exact, report):
    before = exact["2024-3"][age - 1]["pool"].receivables
    exact["2024-3"][age]["pool"] = exact["2024-3"][age]["pool"]._replace(receivables=before - change)
    refused(f"2024-3 age {age}: receivable count changes by fewer than the minimum", comparison.check_changes, exact, report)


def test_the_first_month_is_compared_with_the_exact_count_at_the_cutoff(exact, report):
    counted(report, "2024-1", 1, 8900)  # 76 to 125 fewer than 9,000
    refused("2024-1 age 1: receivable count may change", comparison.check_changes, exact, report)
    counted(report, "2024-1", 1, 8850)
    comparison.check_changes(exact, report)


@pytest.mark.parametrize("age", [17, 19, 24])
def test_exact_counts_of_earlier_reports_enter_the_changes(age, exact, report, monkeypatch):
    """At ages 18 to 21 this report gives no count, but an earlier one may. After age 23 the next exact count follows."""
    near = row(report, "pool_balance", "2025-1", {17: 17, 19: 17, 24: 23}[age])["receivables"]
    if age == 17:
        monkeypatch.setattr(comparison, "earlier", lambda: ({("2025-1", 18): near - 120}, OVERLAP))
        place = 18
    else:
        monkeypatch.setattr(comparison, "earlier", lambda: ({("2025-1", age): near - 60}, OVERLAP))
        place = age
    refused(f"2025-1 age {place}: receivable count may change", comparison.check_changes, exact, report)


# Earlier AEGIS reports

def test_the_earlier_reports_give_these_exact_counts():
    counts, overlap = REAL_EARLIER()
    assert counts == {("2025-1", 18): 22011, ("2025-1", 19): 21370, ("2025-1", 20): 20770, ("2024-3", 24): 20031, ("2024-3", 25): 19446,
                      ("2024-3", 26): 18838, ("2024-1", 25): 16228, ("2024-1", 30): 14098, ("2024-1", 31): 13659, ("2024-1", 32): 13257}
    assert overlap == [18, 19, 20, 21]  # 2025-1 in June to August 2026, and 2024-3 in February and March 2026


def test_a_count_next_to_an_earlier_exact_one_is_withheld_in_all_pools(report):
    for pool in ("2024-1", "2024-3", "2025-1"):
        assert [m["pool_age"] for p in report["pool_balance"]["pools"] if p["pool"].endswith(pool) for m in p["months"] if m["receivables"] is None] == [18, 19, 20, 21]
        assert row(report, "pool_balance", pool, 18)["remaining_share_percent"] and row(report, "delinquency", pool, 18)["days_61_plus"]["receivables"]


@pytest.mark.parametrize("overlap", [[], [18, 19, 20], [18, 19, 20, 21, 22]])
def test_another_overlap_with_earlier_reports_stops(overlap, exact, monkeypatch):
    monkeypatch.setattr(comparison, "earlier", lambda: ({}, overlap))
    refused("pool receivables: withheld months differ from the approved list", comparison.build, exact)


@pytest.fixture
def reports(tmp_path, monkeypatch):
    """A copy of the reports folder that a test may change."""
    folder = tmp_path / "reports"
    shutil.copytree(REPORT.parent, folder, ignore=shutil.ignore_patterns("evidence", "*.csv"))
    monkeypatch.setattr(comparison, "REPORTS", folder)
    assert REAL_EARLIER()
    return folder


def test_a_changed_missing_or_new_earlier_report_stops(reports):
    text = (reports / "auto-transfer.json").read_bytes()
    (reports / "auto-transfer.json").write_bytes(text + b"\n")
    refused("an earlier report changed and has to be assessed again", REAL_EARLIER)
    (reports / "auto-transfer.json").unlink()
    refused("an earlier report cannot be read", REAL_EARLIER)
    (reports / "auto-transfer.json").write_bytes(text.replace(b"\n", b"\r\n"))  # a checkout with other line ends is no change
    REAL_EARLIER()
    for name in ("new-study.json", "folder/new-study.json", "folder/evidence/new-study.json"):
        path = reports / name
        path.parent.mkdir(exist_ok=True)
        path.write_text('{"pool": "Bridgecrest 2025-1"}', encoding="utf-8")
        refused("a report on these pools has not been assessed", REAL_EARLIER)
        path.write_text('{"trust": "Bridgecrest"}', encoding="utf-8")
        refused("a report on these pools has not been assessed", REAL_EARLIER)
        path.write_text('{"pool": "Santander Drive 2024-3", "month": "2025-01"}', encoding="utf-8")
        REAL_EARLIER()


def test_a_later_forecast_on_2024_1_only_needs_months_after_the_window(reports):
    path = reports / "early-warning/2027-02-forecast.json"
    for text, sound in (('{"trust": "Bridgecrest 2024-1", "anchor_month": "2026-12"}', True), ('{"trust": "Bridgecrest 2024-1", "anchor_month": "2025-11"}', False),
                        ('{"trust": "Bridgecrest 2025-1", "anchor_month": "2026-12"}', False)):
        path.write_text(text, encoding="utf-8")
        REAL_EARLIER() if sound else refused("a report on these pools has not been assessed", REAL_EARLIER)


def test_no_earlier_report_names_a_month_at_which_a_group_is_withheld():
    """The alternatives change ages 1 to 4 only, so what earlier reports say stays true in them."""
    hidden = {comparison.month_at(p, age) for p in POOLS for age in range(1, 5)}
    for path in comparison.ASSESSED:
        assert not hidden & set(re.findall(r"\b20\d\d-\d\d\b", (Path("reports") / path).read_text(encoding="utf-8"))), path


def test_true_does_not_pass_for_one(report):
    row(report, "pool_balance", "2024-3", 1)["pool_age"] = True
    refused("report does not match the fixed schema", comparison.validate, report)


# Schema, warnings and forbidden content

def test_the_report_fits_its_schema(report):
    comparison.validate(report)
    assert report["unit"] == "receivable" and report["minimum_receivables"] == 100
    assert [p["pool"] for p in report["delinquency"]["pools"]] == ["Bridgecrest 2024-1", "Bridgecrest 2024-3", "Bridgecrest 2025-1"]


@pytest.mark.parametrize("name, place", PLACES.items())
def test_each_approved_warning_stands_in_its_section_word_for_word(name, place, report):
    notes = (report[place] if place else report)["notes"]
    assert notes[name] == APPROVED[name]
    for change in (lambda: notes.pop(name), lambda: notes.update({name: APPROVED[name].replace(".", "", 1)}), lambda: notes.update({name: ""})):
        change()
        refused("report does not match the fixed schema", comparison.validate, report)
        notes[name] = APPROVED[name]


FORBIDDEN = ("recoveries", "net_losses", "cumulative_losses", "charge_off_receivables", "receivables_charged_off", "printed_60_plus_percent", "days_60_plus",
             "rank", "difference", "all_pools", "average", "total", "loans", "loan_count", "days_31_plus", "current", "reason", "path", "file", "accession")


@pytest.mark.parametrize("name", FORBIDDEN)
def test_any_other_field_is_refused_at_every_level(name, report):
    spots = [report, report["withheld"], *(report[s] for s in SECTIONS), *(report[s]["pools"][0] for s in SECTIONS),
             *(row(report, s, "2024-3", 9) for s in SECTIONS), row(report, "delinquency", "2024-3", 9)["days_61_plus"]]
    for spot in spots:
        spot[name] = 1
        refused("report does not match the fixed schema", comparison.validate, report)
        del spot[name]
    comparison.validate(report)


@pytest.mark.parametrize("section, group, field, value", [
    ("pool_balance", None, "receivables", 8301), ("pool_balance", None, "receivables", 8300.0), ("pool_balance", None, "receivables", None),
    ("pool_balance", None, "remaining_share_percent", 91.25), ("pool_balance", None, "remaining_share_percent", 100.1),
    ("pool_balance", None, "balance_usd_millions", 164123456.78), ("pool_balance", None, "balance_usd_millions", True),
    ("pool_balance", None, "balance_usd_millions", float("nan")), ("pool_balance", None, "pool_age", 24), ("pool_balance", None, "pool_age", 0),
    ("pool_balance", None, "month", "2025-04"), ("delinquency", "days_61_90", "receivables", 50), ("delinquency", "days_61_90", "receivables", 0),
    ("delinquency", "days_61_90", "share_percent", -0.1), ("gross_charge_offs", None, "amount_usd_millions", "1.8"),
    ("gross_charge_offs", None, "amount_usd_millions", None)])
def test_a_value_out_of_form_is_refused(section, group, field, value, report):
    month = row(report, section, "2024-3", 9)
    (month[group] if group else month)[field] = value
    refused("report does not match the fixed schema", comparison.validate, report)


def test_a_withheld_group_may_not_hold_a_value_and_a_published_one_may_not_be_empty(report):
    late = row(report, "delinquency", "2025-1", 2)
    late["days_91_120"] = {"balance_usd_millions": 1.0, "share_percent": 1.0, "receivables": 100}
    refused("schema", comparison.validate, report)
    late["days_91_120"] = None
    row(report, "delinquency", "2025-1", 9)["days_91_120"] = None
    refused("schema", comparison.validate, report)


def test_the_bytes_hold_no_source_detail_and_no_raw_value(invented, records, report):
    text = comparison.encode(report).decode("ascii")
    for word in ("http", "sec.gov", ".htm", "documents", "manifest.json", str(invented), invented.name, "Example Lending", "accession", *(p.cik for p in POOLS)):
        assert word not in text
    assert not re.search(r"\d{10}-\d\d-\d{6}|\d{18}", text)
    raw = {v.text.removeprefix("$ ") for months in records.values() for r in months.values() for k, v in r.items() if k.endswith(("amount", "balance"))}
    assert len(raw) > 300 and not any(value in text for value in raw if value != "0.00")
    numbers = [n for n in re.findall(r": (-?[\d.]+),?\n", text)]
    assert len(numbers) > 1000 and all(re.fullmatch(r"\d+(\.\d)?", n) for n in numbers)


def test_the_report_makes_no_promise_about_people(report):
    text = json.dumps(report).lower()
    assert not re.search(r"anonym|unique|distinct borrower|protects|100 loans|100 people", text)
    assert "not verified as distinct loans or people" in text and "exact figures are public in the sec filings" in text


# Takeout

def test_the_takeout_shares_in_the_approved_note_are_computed_again(exact, records, monkeypatch):
    comparison.check_takeout(records)
    monkeypatch.setattr(comparison, "TAKEOUT", TAKEOUT | {"2024-3": Decimal("0.8")})
    refused("2024-3: takeout share differs from the approved note", comparison.check_takeout, records)


def test_a_small_takeout_total_stops(records):
    changed = copy.deepcopy(records)
    for month in ("2024-01", "2024-02"):
        value = changed["2024-1"][month]["takeout_receivable_count"]
        changed["2024-1"][month]["takeout_receivable_count"] = value._replace(value=49)
    refused("2024-1: takeout covers fewer receivables than the minimum", comparison.check_takeout, changed)


def test_the_note_and_the_constants_agree():
    """The real constants, not the invented ones."""
    text = Path(comparison.__file__).read_text(encoding="utf-8")
    assert re.search(r'TAKEOUT = \{"2024-1": Decimal\("1.2"\), "2024-3": Decimal\("0.7"\), "2025-1": Decimal\("0.9"\)\}', text)
    assert "equal 1.2%, 0.7% and 0.9% of the original balance of Bridgecrest 2024-1, 2024-3 and 2025-1" in APPROVED["remaining_balance"]
    assert 'APPROVED_MANIFEST = "945e533a93a40e2da4917689da09d9a60bed5e884c007856be5cbc75c76f370b"' in text


# Source gate and writing

def run(folder, capsys, *extra, code=0):
    if code:
        with pytest.raises(SystemExit) as stop:
            comparison.main(["--archive", str(folder), *extra])
        assert stop.value.code == code
    else:
        comparison.main(["--archive", str(folder), *extra])
    output = capsys.readouterr()
    assert not output.err and str(folder) not in output.out and folder.name not in output.out and "Traceback" not in output.out
    return output.out


@pytest.fixture
def saved():
    """A report from an earlier run. No failure may change it."""
    comparison.REPORT.write_bytes(b"earlier report\n")
    yield comparison.REPORT
    assert [p.name for p in comparison.REPORT.parent.iterdir()] == ["pool-comparison.json"]
    comparison.REPORT.unlink()


def test_two_runs_give_the_same_bytes_and_check_finds_any_change(invented, saved, capsys):
    assert "1068 values published, 105 withheld" in run(invented, capsys)
    first = saved.read_bytes()
    assert first.endswith(b"}\n") and b"\r" not in first and json.loads(first)["source_manifest_sha256"] == comparison.APPROVED_MANIFEST
    run(invented, capsys)
    assert saved.read_bytes() == first
    assert "matches" in run(invented, capsys, "--check")
    saved.write_bytes(first.replace(b"1.", b"2.", 1))
    changed = saved.read_bytes()
    assert "STOP rebuild differs from the saved report" in run(invented, capsys, "--check", code=1)
    assert saved.read_bytes() == changed


def test_check_without_a_saved_report_stops_and_writes_nothing(invented, capsys):
    assert "STOP saved report cannot be read" in run(invented, capsys, "--check", code=1)
    assert not comparison.REPORT.exists()


def test_the_number_of_values_is_counted_from_the_report(report):
    """17 values for each of 3 pools and 23 ages."""
    assert comparison.tally(report) == (1068, 105) and 1068 + 105 == 17 * 3 * 23


def test_another_manifest_stops(invented, saved, capsys, monkeypatch):
    monkeypatch.setattr(comparison, "APPROVED_MANIFEST", "0" * 64)
    assert run(invented, capsys, code=1) == "STOP source manifest is not the approved one\n"
    assert saved.read_bytes() == b"earlier report\n"


def test_a_missing_archive_stops(tmp_path, saved, capsys):
    assert run(tmp_path / "private", capsys, code=1) == "STOP source manifest cannot be read\n"
    assert saved.read_bytes() == b"earlier report\n"


@pytest.mark.parametrize("change, words", [
    ({("2024-3", 9): {8: ("987.65", "3")}}, "2024-3 2025-03 amount roll-forward: does not reconcile"),
    ({("2024-1", 30): {8: ("(987.65", "3")}}, "2024-1 2026-06: line 8 amount: unexpected sign"),
    ({("2025-1", 9): {52: ("", "3")}}, "2025-1 2025-09: line 52: amount missing")])
def test_one_bad_certificate_stops_the_report_even_outside_the_window(change, words, tmp_path, saved, capsys, monkeypatch):
    monkeypatch.setattr(comparison, "APPROVED_MANIFEST", build(tmp_path, change))
    output = run(tmp_path, capsys, code=1)
    assert output == f"STOP {words}\n" and "987" not in output
    assert saved.read_bytes() == b"earlier report\n"


@pytest.mark.parametrize("name", ["load", "measures", "check_takeout"])
def test_a_source_check_that_fails_or_breaks_leaves_the_saved_report(name, invented, saved, capsys, monkeypatch):
    for error, words in ((source.Refusal("fixed words"), "STOP fixed words\n"), (RuntimeError("C:/private/987.65"), "STOP unexpected error\n")):
        def fail(*_):
            raise error
        monkeypatch.setattr(comparison, name, fail)
        assert run(invented, capsys, code=1) == words
        assert saved.read_bytes() == b"earlier report\n"


@pytest.mark.parametrize("name", ["withheld", "build", "validate", "earlier", "exchange", "audit", "check_changes", "consistent", "alternatives", "joint", "sponsor_total"])
@pytest.mark.parametrize("exists", [True, False])
def test_a_privacy_check_that_fails_or_breaks_is_not_verified_and_writes_nothing(name, exists, invented, saved, capsys, monkeypatch):
    if not exists:
        saved.unlink()
    for error in (source.Refusal("fixed words"), RuntimeError("C:/private/987.65")):
        def fail(*_):
            raise error
        monkeypatch.setattr(comparison, name, fail)
        for extra in ((), ("--check",)):
            output = run(invented, capsys, *extra, code=1)
            assert output.startswith("NOT VERIFIED ") and output.count("\n") == 1 and "987" not in output and "private" not in output
            assert "SHA" not in output and "published" not in output
        assert [p.name for p in saved.parent.iterdir()] == ([saved.name] if exists else [])
        assert not exists or saved.read_bytes() == b"earlier report\n"
    saved.touch()


def test_a_failed_write_leaves_the_saved_report_and_no_partial_file(invented, saved, capsys, monkeypatch):
    def fail(*_):
        raise OSError(5, "private", "C:/private/file")
    monkeypatch.setattr(comparison.os, "replace", fail)
    assert run(invented, capsys, code=1) == "STOP report cannot be written\n"
    assert saved.read_bytes() == b"earlier report\n"


def test_a_wrong_command_line_does_not_repeat_its_arguments(capsys):
    for arguments in (["--archive", "C:/private", "folder/987.65"], ["C:/private/987.65"], ["--archive"], []):
        with pytest.raises(SystemExit) as stop:
            comparison.main(arguments)
        output = capsys.readouterr()
        assert stop.value.code == 2 and "--archive FOLDER" in output.err and not output.out
        assert "private" not in output.err and "987" not in output.err


def test_the_module_reads_through_the_shared_reader_and_names_no_local_path():
    text = Path(comparison.__file__).read_text(encoding="utf-8")
    assert "HTMLParser" not in text and "html" not in text and "environ" not in text and not re.search(r"\b[A-Za-z]:[\\/]|/Users/|/home/", text)
    assert comparison.printed is source.printed and comparison.sources is source.sources and comparison.reconcile is source.reconcile


# The saved draft and its document

def test_the_document_states_what_the_validation_asked_for():
    text = " ".join(DOCUMENT.read_text(encoding="utf-8").split())
    for sentence in (
            "From the September 2025 collection period on the printed ratio is higher than the calculated one in every month and pool",
            "The cause has not been established.",
            "do not establish whether the servicing policy changed again after January 2025",
            "That no such document was found does not show that nothing changed.",
            "0.5% of the opening balance of loan-months",
            "A reader can therefore estimate them approximately.",
            "One group at a time",
            "All groups at once"):
        assert text.count(sentence) == 1, sentence
    assert "rare for loans" not in text and "compared by hand" not in text


def test_the_document_quotes_the_large_moves_of_the_earlier_report():
    """0.5% is a share of balance, over nine month pairs, for two starting groups. The third is withheld there."""
    report = json.loads(Path("reports/portfolio-auto.json").read_bytes())
    months = [m["month"] for m in report["monthly"]]
    assert (months[0], months[-1], len(months)) == ("2026-01", "2026-10", 10)
    assert [comparison.pool_age(source.POOLS[0], m) for m in (months[0], months[-1])] == [25, 34]
    moves = {name: row["shares"]["percent"]["two_or_more_worse"] for name, row in report["transitions"].items()}
    assert moves["0"] == moves["1-30"] == 0.5 and moves["31-60"] is None


def test_the_saved_report_fits_the_schema_and_the_approved_manifest():
    content = REPORT.read_bytes()
    saved = json.loads(content)
    assert saved["source_manifest_sha256"] == "945e533a93a40e2da4917689da09d9a60bed5e884c007856be5cbc75c76f370b"
    comparison.validate(saved | {"source_manifest_sha256": comparison.APPROVED_MANIFEST})
    assert comparison.encode(saved) == content and comparison.tally(saved) == (1068, 105)


def test_the_document_shows_the_saved_values_and_every_warning_beside_its_table():
    text, saved = DOCUMENT.read_text(encoding="utf-8"), json.loads(REPORT.read_bytes())
    assert all(text.count(note) == 1 for note in APPROVED.values())
    parts = dict(zip(("pool_balance", "delinquency", "gross_charge_offs"), re.split(r"^## ", text, flags=re.M)[3:6]))
    for name, place in PLACES.items():
        assert not place or APPROVED[name] in parts[place]
    show = lambda value: "withheld" if value is None else f"{value:.1f}%"
    pools = [p["pool"].removeprefix("Bridgecrest ") for p in saved["delinquency"]["pools"]]
    for age in (1, 2, 3, 4, 6, 9, 12, 15, 18, 21, 23):
        shares = [f"{row(saved, 'pool_balance', p, age)['remaining_share_percent']:.1f}%" for p in pools]
        assert f"| {age} | " + " | ".join(shares) + " |\n" in parts["pool_balance"]
        for group in ("days_31_60", *PARTS, "days_61_plus"):
            cells = [row(saved, "delinquency", p, age)[group] for p in pools]
            assert f"| {age} | " + " | ".join(show(c and c["share_percent"]) for c in cells) + " |\n" in parts["delinquency"]
        for p, own in zip(pools, re.split(r"^### ", parts["gross_charge_offs"], flags=re.M)[1:]):
            loss = row(saved, "gross_charge_offs", p, age)
            amount = "withheld" if loss["amount_usd_millions"] is None else f"USD {loss['amount_usd_millions']:.1f} million"
            assert own.startswith("Bridgecrest " + p) and f"| {age} | {amount} | {show(loss['share_of_opening_balance_percent'])} |\n" in own


@pytest.mark.skipif(not os.environ.get("AEGIS_POOL_ARCHIVE"), reason="NOT RUN: AEGIS_POOL_ARCHIVE does not name the private SEC archive")
def test_the_real_archive_rebuilds_the_saved_report(capsys):
    import subprocess
    done = subprocess.run([sys.executable, "benchmarks/pool_comparison.py", "--archive", os.environ["AEGIS_POOL_ARCHIVE"], "--check"],
                          capture_output=True, text=True)
    assert done.returncode == 0 and "matches" in done.stdout and not done.stderr
