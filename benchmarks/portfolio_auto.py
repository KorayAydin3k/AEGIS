"""Aggregate monthly portfolio report for one public auto trust. No model is fitted. Run from the AEGIS root."""
import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import NamedTuple
import xml.etree.ElementTree as ET

from auto_panel import NS, ROOT, digest, obtain

MANIFEST = ROOT / "benchmarks/auto_transfer_sources.json"
REPORT = ROOT / "reports/portfolio-auto.json"
POOL, CIK = "2024-1", "2006743"
MINIMUM = 50
HIDDEN = f"below {MINIMUM} loans"
BUCKETS = ("0", "1-30", "31-60", "61-90", "91+")
NOTES = (
    "Amounts are net of reversals. Rates divide a month's amount by the active balance at the end of the month before. They are not annualized.",
    "Net loss subtracts every recovery of the month, including recoveries on older charge-offs. It gives neither a recovery rate nor a loss given default.",
    "Delinquency shares cover active loans with a stated status. The share of active balance without one is listed separately and is high in 2026-07.",
    "The number of loans with a recovery in 2026-06 is more than twice that of any other month. The files do not explain it.",
    "One trust and ten months. Months overlap with earlier AEGIS studies, so this is a description and not a new model test.")
MOVES = ("improved", "same", "one_bucket_worse", "two_or_more_worse", "charged_off", "closed", "not_given")


class Loan(NamedTuple):
    balance: Decimal | None
    days: Decimal | None
    charged: Decimal | None
    recovered: Decimal | None

    @property
    def active(self):
        return self.balance is not None and self.balance > 0


def read(path, end):
    """Loans of one exhibit by asset number. Error messages never name a loan."""
    year, month, day = end.split("-")
    rows = {}
    for _, row in ET.iterparse(path):
        if row.tag != NS + "assets":
            continue

        def number(key):
            text = row.findtext(NS + key)
            if text is None:
                return None
            try:
                value = Decimal(text)
            except InvalidOperation:
                raise ValueError(f"Invalid {key} in {path.name}") from None
            if not value.is_finite():
                raise ValueError(f"Invalid {key} in {path.name}")
            return value

        key = row.findtext(NS + "assetNumber")
        if not key or key in rows or row.findtext(NS + "reportingPeriodEndingDate") != f"{month}-{day}-{year}":
            raise ValueError(f"Duplicate or absent loan number, or wrong reporting date in {path.name}")
        rows[key] = Loan(number("reportingPeriodActualEndBalanceAmount"), number("currentDelinquencyStatus"),
                         number("chargedoffPrincipalAmount"), number("recoveredAmount"))
        row.clear()
    if not rows:
        raise ValueError(f"No loans in {path.name}")
    return rows


def bucket(days):
    if days is None:
        return None
    if days < 0:
        raise ValueError("Negative delinquency")
    return BUCKETS[sum(days > limit for limit in (0, 30, 60, 90))]


def move(before, after):
    """Where a loan that was active with a stated status stands one month later."""
    if after.charged is not None and after.charged > 0:
        return "charged_off"
    if after.balance is None:
        return "not_given"
    if after.balance <= 0:
        return "closed"
    state = bucket(after.days)
    if state is None:
        return "not_given"
    step = BUCKETS.index(state) - BUCKETS.index(bucket(before.days))
    return "improved" if step < 0 else ("same", "one_bucket_worse")[step] if step < 2 else "two_or_more_worse"


def percent(part, whole, digits):
    return float(round(100 * part / whole, digits))


def round_half_up(count, step):
    """Nearest multiple of an even step, ties up: 50 gives 100 in hundreds. The built-in round() would give 0."""
    return (count + step // 2) // step * step


def shares(cells):
    """Balance shares from {name: (loans, balance)}.

    Cells of 1 to 49 loans are merged, with the next smallest cells if needed, until the merged group holds
    at least 50. The remainder of the published shares therefore never describes a smaller group. Charge-offs
    are the main result, so they fill a merged group only when no other cell is left.
    """
    if sum(n for n, _ in cells.values()) < MINIMUM:
        return None
    total = sum(amount for _, amount in cells.values())
    ordered = sorted((name for name in cells if cells[name][0]), key=lambda name: cells[name][0])
    small = [name for name in ordered if cells[name][0] < MINIMUM]
    fillers = sorted((name for name in ordered if name not in small), key=lambda name: name == "charged_off")
    while small and sum(cells[name][0] for name in small) < MINIMUM:
        small.append(fillers.pop(0))
    result = {name: None if name in small else percent(amount, total, 1) for name, (_, amount) in cells.items()}
    combined = dict(members=[name for name in cells if name in small],
                    percent=percent(sum(cells[name][1] for name in small), total, 1)) if small else None
    return dict(percent=result, combined=combined)


def tally(names, pairs):
    cells = {name: [0, Decimal(0)] for name in names}
    for name, balance in pairs:
        cells[name][0] += 1
        cells[name][1] += balance
    return {name: tuple(cell) for name, cell in cells.items()}


def month_row(month, filed, loans, previous):
    active = [loan for loan in loans.values() if loan.active]
    balance = sum(loan.balance for loan in active)
    unknown = [loan.balance for loan in active if loan.days is None]
    absent = sum(loan.balance is None for loan in loans.values())
    amounts, counts = {}, {}
    for field in ("charged", "recovered"):
        values = [getattr(loan, field) or Decimal(0) for loan in loans.values()]
        amounts[field], counts[field] = sum(values), sum(value > 0 for value in values)
    if any(0 < n < MINIMUM for n in (len(active), *counts.values())):
        raise ValueError(f"A total of {month} describes fewer than {MINIMUM} loans")
    base = previous and sum(loan.balance for loan in previous.values() if loan.active)
    return dict(
        month=month, filed=filed, loans_in_file=len(loans), active_loans=len(active), active_balance=int(round(balance)),
        delinquency=shares(tally(BUCKETS, ((bucket(loan.days), loan.balance) for loan in active if loan.days is not None))),
        balance_not_given_rounded=HIDDEN if 0 < absent < MINIMUM else round_half_up(absent, MINIMUM),
        status_not_given=(HIDDEN if 0 < len(unknown) < MINIMUM
                          else percent(sum(unknown), balance, 1) if active else None),
        charged_off=int(round(amounts["charged"])), charged_off_loans=counts["charged"],
        recovered=int(round(amounts["recovered"])), recovered_loans=counts["recovered"],
        charge_off_rate_percent=percent(amounts["charged"], base, 2) if base else None,
        net_loss_rate_percent=percent(amounts["charged"] - amounts["recovered"], base, 2) if base else None)


def summarize(months):
    """Report from [(month, filed, loans)] in calendar order."""
    monthly, moves, previous = [], {name: [] for name in BUCKETS}, None
    for month, filed, loans in months:
        if previous is not None:
            if loans.keys() != previous.keys():
                raise ValueError(f"The file of {month} does not hold the same loans as the month before")
            for key, before in previous.items():
                if before.active and before.days is not None:
                    moves[bucket(before.days)].append((move(before, loans[key]), before.balance))
        monthly.append(month_row(month, filed, loans, previous))
        previous = loans
    transitions = {}
    for name, pairs in moves.items():
        result = shares(tally(MOVES, pairs))
        transitions[name] = dict(loan_months_rounded=round_half_up(len(pairs), 100) if result else None, shares=result)
    return dict(monthly=monthly, transitions=transitions)


def run(folder):
    sources = json.loads(MANIFEST.read_bytes())[POOL]
    if [s["month"] for s in sources] != [f"2026-{i:02}" for i in range(1, 11)]:
        raise ValueError("Expected ten consecutive months")
    months = ((s["month"], s["filed"], read(obtain(folder / CIK, s, False), s["end"])) for s in sources)
    return dict(report_id="portfolio-auto", pool="Bridgecrest " + POOL, currency="USD",
                source_manifest_sha256=digest(MANIFEST), minimum_loans=MINIMUM, notes=NOTES, **summarize(months))


def encode(report):
    return (json.dumps(report, indent=2, allow_nan=False) + "\n").encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-transfer")
    parser.add_argument("--check", action="store_true", help="Compare with the saved report and write nothing")
    args = parser.parse_args()
    content = encode(run(args.data))
    if args.check:
        if content != REPORT.read_bytes():
            raise SystemExit("Rebuild differs from the saved report")
        print("Rebuild matches the saved report byte for byte")
    else:
        REPORT.write_bytes(content)
        print("Created " + REPORT.relative_to(ROOT).as_posix())
