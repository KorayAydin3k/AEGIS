"""Aggregate concentration report for one public auto trust. No model is fitted. Run from the AEGIS root."""
import argparse
import json
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import NamedTuple
import xml.etree.ElementTree as ET

from auto_panel import NS, ROOT, digest, obtain
from portfolio_auto import BUCKETS, CIK, MANIFEST, MINIMUM, POOL, bucket, encode, round_half_up
from portfolio_auto import REPORT as PORTFOLIO

REPORT = ROOT / "reports/portfolio-concentration.json"
MONTHS = [f"2026-{i:02}" for i in range(1, 11)]
DETAIL = MONTHS[-1]
EDGES = (15000, 20000, 25000, 30000)
BANDS = ("Under 15,000", "15,000 to under 20,000", "20,000 to under 25,000", "25,000 to under 30,000", "30,000 and over")
DIMENSIONS = ("state", "make", "original_amount", "model_year")
RANKED = ("state", "make")
SLICES = (1, 5, 10)
OTHER = "Other"
NOTES = (
    "Shares divide by the balance of all loans with an ending balance above zero in the same month. Shares and loan counts are rounded, so a table need not add up to 100% or to the number of active loans.",
    "A state or make is named only if it has at least 50 active loans in each of the ten months. All others form one group that also holds at least 50 loans in every month.",
    "Top 5 and top 10 rank the named groups anew in every month. Membership can change, so the series measures overall concentration and not the performance of a fixed set of groups.",
    "HHI is the sum of squared shares on a scale to 10,000. It counts Other as one group and is therefore slightly higher than with every small group counted separately.",
    "Model years are merged from the oldest and the newest end until each end group has at least 50 active loans in every month. The rule uses loan counts only. The five amount bands were set after a first look at their distribution.",
    "State is the current state of the borrower as reported and can differ from the state at origination. Make is the reported brand and not the parent company.",
    "The largest loans are the n highest ending balances, where n is the stated percentage of active loans rounded up. Loans of equal balance at the cutoff do not change the share.",
    "No exact figure for fewer than 50 loans follows from the report. Rounded monthly shares still allow a rough estimate of how many loans left a part of the pool.",
    "One trust and ten months. A share shows where the balance lies. It does not show that a state or make carries more risk, and it does not describe the sector.")


class Loan(NamedTuple):
    balance: Decimal
    state: str
    make: str
    amount: Decimal
    year: int
    days: Decimal | None


class Value(NamedTuple):
    """The loans behind one published number. Values of the stage 3A report have own=False."""
    month: str
    name: str
    loans: frozenset
    own: bool


def fold(make):
    return " ".join("".join(c if c.isalnum() else " " for c in make.upper()).split())


def read(path, end):
    """Active loans by number, and all loan numbers of one exhibit. Error messages never name a loan or a value."""
    year, month, day = end.split("-")
    active, numbers = {}, set()
    for _, row in ET.iterparse(path):
        if row.tag != NS + "assets":
            continue

        def text(key):
            return (row.findtext(NS + key) or "").strip()

        def number(key):
            if not text(key):
                return None
            try:
                value = Decimal(text(key))
            except InvalidOperation:
                raise ValueError(f"Invalid {key} in {path.name}") from None
            if not value.is_finite():
                raise ValueError(f"Invalid {key} in {path.name}")
            return value

        key = text("assetNumber")
        if not key or key in numbers or text("reportingPeriodEndingDate") != f"{month}-{day}-{year}":
            raise ValueError(f"Duplicate or absent loan number, or wrong reporting date in {path.name}")
        numbers.add(key)
        balance = number("reportingPeriodActualEndBalanceAmount")
        if balance is not None and balance > 0:
            loan = Loan(balance, text("obligorGeographicLocation"), fold(text("vehicleManufacturerName")), number("originalLoanAmount"),
                        text("vehicleModelYear"), number("currentDelinquencyStatus"))
            for field, valid in (("obligorGeographicLocation", re.fullmatch("[A-Z]{2}", loan.state)), ("vehicleManufacturerName", loan.make),
                                 ("originalLoanAmount", loan.amount is not None and loan.amount > 0),
                                 ("vehicleModelYear", re.fullmatch("(19|20)[0-9]{2}", loan.year))):
                if not valid:
                    raise ValueError(f"Absent or invalid {field} for an active loan in {path.name}")
            active[key] = loan._replace(year=int(loan.year))
        row.clear()
    if not active:
        raise ValueError(f"No active loans in {path.name}")
    return active, numbers


def band(amount):
    return BANDS[sum(amount >= edge for edge in EDGES)]


def named(table):
    """Groups shown by name in all months, from {month: {group: loans}}. The rest is empty or large in every month."""
    last = list(table.values())[-1]
    groups = {group for row in table.values() for group in row}
    large = sorted((g for g in groups if all(row[g] >= MINIMUM for row in table.values())), key=lambda g: (-last[g], g))
    while large and any(0 < sum(row[g] for g in groups.difference(large)) < MINIMUM for row in table.values()):
        large.pop()
    return set(large)


def years(table):
    """Label of each model year, the same in all months. None if the merged ends meet."""
    order = sorted({year for row in table.values() for year in row})

    def large(group):
        return all(sum(row[year] for year in group) >= MINIMUM for row in table.values())

    first = next((i for i in range(1, len(order) + 1) if large(order[:i])), None)
    last = next((i for i in range(1, len(order) + 1) if large(order[-i:])), None)
    if first is None or first + last > len(order):
        return None
    groups = [order[:first]]
    for year in order[first:len(order) - last]:
        if large([year]):
            groups.append([year])
        else:
            groups[-1].append(year)
    labels = {year: f"{group[0]} to {group[-1]}" if len(group) > 1 else str(year) for group in groups for year in group}
    labels |= {year: f"{groups[0][-1]} and earlier" for year in groups[0]}
    return labels | {year: f"{order[-last]} and later" for year in order[-last:]}


def audit(values):
    """Stop if a number, or the difference of two numbers of one month, describes 1 to 49 loans.

    The whole pool contains every group, so the difference to it covers what is left of 100%. Two groups that only
    overlap can share fewer loans than the minimum. What the published counts reveal about that is checked in combine().
    """
    for month in {value.month for value in values}:
        rows = [value for value in values if value.month == month]
        if not any(value.name == "all" for value in rows):
            raise ValueError("The audit needs the whole pool of each month")
        for value in rows:
            for other in rows:
                if value.own or other.own:
                    sizes = [len(value.loans)] if value.own else []
                    if other.loans <= value.loans:
                        sizes.append(len(value.loans) - len(other.loans))
                    if any(0 < size < MINIMUM for size in sizes):
                        raise ValueError("A published number or difference describes fewer than the minimum number of loans")


def summarize(months):
    """Report figures from [(month, {loan number: Loan})] in calendar order."""
    values, groups = [], {}
    for name in DIMENSIONS:
        read_group = {"original_amount": lambda loan: band(loan.amount), "model_year": lambda loan: loan.year}.get(
            name, lambda loan: getattr(loan, name))
        table = {month: Counter(map(read_group, loans.values())) for month, loans in months}
        if name == "model_year":
            labels = years(table)
            if labels is None:
                continue
        elif name == "original_amount":
            labels = {label: label for label in BANDS}
        else:
            labels = {group: group for group in named(table)}
        for month, loans in months:
            cells = groups[name, month] = {}
            for key, loan in loans.items():
                cells.setdefault(labels.get(read_group(loan), OTHER), set()).add(key)

    def share(month, name, keys):
        """The only way to a published share. It records the loans behind it for the audit."""
        values.append(Value(month, name, frozenset(keys), True))
        return 100 * sum(pool[month][key].balance for key in keys) / balance[month]

    pool, balance = dict(months), {month: sum(loan.balance for loan in loans.values()) for month, loans in months}
    exact, order, series = {}, {}, {name: [] for name in RANKED}
    for (name, month), cells in groups.items():
        exact[name, month] = {label: share(month, f"{name}: {label}", keys) for label, keys in cells.items()}
        order[name, month] = sorted(cells, key=lambda label: (label == OTHER, -exact[name, month][label], label))
    for name in RANKED:
        for month in pool:
            ranked = [label for label in order[name, month] if label != OTHER]
            row = dict(month=month)
            for size in (5, 10):
                row[f"top{size}_percent"] = None if len(ranked) < size else float(round(share(
                    month, f"{name}: top {size}", set().union(*(groups[name, month][label] for label in ranked[:size]))), 1))
            series[name].append(row | dict(hhi=int(round(sum(part ** 2 for part in exact[name, month].values())))))

    detail = months[-1][0]
    dimensions = {}
    for name in DIMENSIONS:
        labels = order.get((name, detail))
        if labels and name not in RANKED:
            labels = [label for label in BANDS if label in labels] if name == "original_amount" else sorted(labels)
        dimensions[name] = labels and [dict(group=label, share_percent=float(round(exact[name, detail][label], 1)),
                                            loans_rounded=round_half_up(len(groups[name, detail][label]), MINIMUM)) for label in labels]
    loans, largest = pool[detail], []
    by_balance = sorted(loans, key=lambda key: (-loans[key].balance, key))
    for size in SLICES:
        n = cutoff(size, len(loans))
        shown = n >= MINIMUM
        largest.append(dict(percent_of_loans=size, loans_rounded=round_half_up(n, MINIMUM) if shown else None,
                            share_percent=float(round(share(detail, f"largest {size}%", by_balance[:n]), 1)) if shown else None))

    for month, loans in months:
        states = {name: {key for key, loan in loans.items() if bucket(loan.days) == name} for name in (*BUCKETS, None)}
        published = {"all": set(loans), "3A stated": set(loans) - states[None], **{f"3A {name}": keys for name, keys in states.items()}}
        # Stage 3A withholds or merges groups below the minimum, so only its large groups are known.
        values.extend(Value(month, name, frozenset(keys), False) for name, keys in published.items() if name == "all" or len(keys) >= MINIMUM)
    audit(values)
    return dict(active_loans=len(pool[detail]), active_balance=int(round(balance[detail])),
                dimensions=dimensions, series=series, largest_loans=largest)


def complete(summary, manifest, portfolio):
    return dict(report_id="portfolio-concentration", pool="Bridgecrest " + POOL, currency="USD", source_manifest_sha256=manifest,
                portfolio_report_sha256=portfolio, minimum_loans=MINIMUM, detail_month=DETAIL, notes=list(NOTES), **summary)


def whole(low, high, step=1):
    return lambda value: type(value) is int and low <= value <= high and value % step == 0


def share_value(value):
    return type(value) is float and 0 <= value <= 100 and round(value, 1) == value


def optional(check):
    return lambda value: value is None or check(value)


def pattern(text):
    return lambda value: type(value) is str and re.fullmatch(text, value) is not None


LABELS = dict(state=pattern("[A-Z]{2}|Other"), make=pattern("[A-Z0-9]+( [A-Z0-9]+)*|Other"), original_amount=lambda value: value in BANDS,
              model_year=pattern("[0-9]{4}( and earlier| to [0-9]{4}| and later)?"))
ROUNDED = whole(MINIMUM, 10 ** 6, MINIMUM)
SCHEMA = dict(
    report_id=lambda value: value == "portfolio-concentration", pool=lambda value: value == "Bridgecrest " + POOL, currency=lambda value: value == "USD",
    source_manifest_sha256=pattern("[0-9a-f]{64}"), portfolio_report_sha256=pattern("[0-9a-f]{64}"), minimum_loans=whole(MINIMUM, MINIMUM),
    detail_month=lambda value: value == DETAIL, notes=lambda value: value == list(NOTES), active_loans=whole(MINIMUM, 10 ** 6), active_balance=whole(1, 10 ** 12),
    dimensions={name: [dict(group=LABELS[name], share_percent=share_value, loans_rounded=ROUNDED)] for name in DIMENSIONS},
    series={name: [dict(month=lambda value: value in MONTHS, top5_percent=optional(share_value), top10_percent=optional(share_value),
                        hhi=whole(1, 10000))] for name in RANKED},
    largest_loans=[dict(percent_of_loans=lambda value: value in SLICES, loans_rounded=optional(ROUNDED), share_percent=optional(share_value))])


def fits(value, rule):
    if isinstance(rule, dict):
        return type(value) is dict and list(value) == list(rule) and all(fits(value[key], rule[key]) for key in rule)
    if isinstance(rule, list):
        return type(value) is list and all(fits(item, rule[0]) for item in value)
    return rule(value)


def validate(report):
    """Allow the listed fields, types and list lengths only."""
    withheld = type(report.get("dimensions")) is dict and report["dimensions"].get("model_year", 0) is None
    checked = {**report, "dimensions": {**report["dimensions"], "model_year": []}} if withheld else report
    if not (fits(checked, SCHEMA) and all([row["month"] for row in rows] == MONTHS for rows in report["series"].values())
            and [row["percent_of_loans"] for row in report["largest_loans"]] == list(SLICES)
            and all((row["loans_rounded"] is None) == (row["share_percent"] is None) for row in report["largest_loans"])
            and all(len({row["group"] for row in rows}) == len(rows) for rows in checked["dimensions"].values())):
        raise ValueError("The report does not match the fixed schema")


def cutoff(percent, loans):
    return (percent * loans + 99) // 100


def margins(rounded, total):
    """Smallest and largest true count behind each rounded count of a table, given the exact total and the minimum."""
    half = MINIMUM // 2
    low, high = [max(MINIMUM, count - half) for count in rounded], [count + half - 1 for count in rounded]
    return [(max(a, total - (sum(high) - b)), min(b, total - (sum(low) - a))) for a, b in zip(low, high)]


def overlap(first, second, total):
    """Smallest and largest possible number of loans in two groups of different tables. Both can occur."""
    return max(0, first[0] + second[0] - total), min(first[1], second[1])


def combine(report):
    """Stop if the published counts show that a cell of two tables holds fewer loans than the minimum.

    A union of groups contains such a cell, so its largest possible size is no smaller. The largest loans enter as
    the exact sizes between the cutoffs. This covers what a reader can derive from counts. It does not say that
    each real cell holds the minimum number of loans.
    """
    total = report["active_loans"]
    slices = [cutoff(row["percent_of_loans"], total) for row in report["largest_loans"] if row["loans_rounded"] is not None]
    parts = [b - a for a, b in zip([0, *slices], [*slices, total])]
    tables = [[(total, total)], [(size, size) for size in parts],
              *(margins([row["loans_rounded"] for row in rows], total) for rows in report["dimensions"].values() if rows)]
    for i, table in enumerate(tables):
        for other in tables[i + 1:]:
            for first in table:
                for second in other:
                    low, high = overlap(first, second, total)
                    if high < max(low, MINIMUM):
                        raise ValueError("The published counts isolate fewer than the minimum number of loans or contradict the total")


def search(content, numbers):
    """No loan number may occur anywhere in the bytes to be written."""
    if any(number.encode() in content for number in numbers):
        raise ValueError("A loan number occurs in the report")


def reconcile(months):
    portfolio = json.loads(PORTFOLIO.read_bytes())
    expected = [(row["month"], row["active_loans"], row["active_balance"]) for row in portfolio["monthly"]]
    found = [(month, len(loans), int(round(sum(loan.balance for loan in loans.values())))) for month, loans in months]
    if found != expected or portfolio["source_manifest_sha256"] != digest(MANIFEST):
        raise ValueError("Active loans or balances differ from the monthly portfolio report")


def run(folder):
    """Bytes of the report. Every check has passed when they are returned."""
    sources = json.loads(MANIFEST.read_bytes())[POOL]
    if [source["month"] for source in sources] != MONTHS:
        raise ValueError("Expected ten consecutive months")
    months, numbers = [], set()
    for source in sources:
        loans, found = read(obtain(folder / CIK, source, False), source["end"])
        months.append((source["month"], loans))
        numbers |= found
    reconcile(months)
    report = complete(summarize(months), digest(MANIFEST), digest(PORTFOLIO))
    validate(report)
    combine(report)
    content = encode(report)
    search(content, numbers)
    return content


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-transfer")
    parser.add_argument("--check", action="store_true", help="Compare with the saved report and write nothing")
    args = parser.parse_args(arguments)
    content = run(args.data)
    if args.check:
        if content != REPORT.read_bytes():
            raise SystemExit("Rebuild differs from the saved report")
        print("Rebuild matches the saved report byte for byte")
    else:
        REPORT.write_bytes(content)
        print("Created " + REPORT.name)


if __name__ == "__main__":
    main()
