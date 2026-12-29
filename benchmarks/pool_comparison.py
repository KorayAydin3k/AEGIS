"""Three Bridgecrest auto pools side by side at the same pool age, from monthly servicer certificates. No model, ranking or difference."""
import argparse
import hashlib
import json
import os
import re
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from math import floor
from pathlib import Path
from typing import NamedTuple

from pool_comparison_source import MANIFEST, POOLS, Refusal, printed, read_pool, reconcile, sources

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
REPORT = REPORTS / "pool-comparison.json"
APPROVED_MANIFEST = "945e533a93a40e2da4917689da09d9a60bed5e884c007856be5cbc75c76f370b"
AGES = range(1, 24)
MINIMUM = 100  # receivables behind a published group, in each of the three pools
COUNT, BALANCE, SHARE = 50, 100_000, Decimal("0.1")  # rounding steps: receivables, USD, percent
NARROW = 1_000_000  # USD. Two alternatives for a withheld balance have to lie at least this far apart.
PARTS = ("days_61_90", "days_91_120")  # together 61+, so one alone would give the other away
LATE = ("days_31_60", *PARTS, "days_61_plus")
LOSS, POOL_COUNT = "gross_charge_offs", "pool_receivables"
# Pool ages at which a group is withheld in all pools. The data has to call for exactly this list, or no report is written.
# The last entry goes beyond the list approved with the metrics. It answers the exact numbers in earlier AEGIS reports, see earlier().
WITHHELD = {"days_61_90": [1, 2, 3, 4], "days_91_120": [1, 2, 3, 4], "days_61_plus": [1], LOSS: [1, 2], POOL_COUNT: [18, 19, 20, 21]}
TAKEOUT = {"2024-1": Decimal("1.2"), "2024-3": Decimal("0.7"), "2025-1": Decimal("0.9")}  # percent, as stated in the note below
NOTES = {
    "pool_age": "Pool age counts months since the cutoff date. It is not the age of the loans. Bridgecrest 2024-1 and 2025-1 start in January, one year apart. Bridgecrest 2024-3 starts in July. Effects of pool age cannot be separated from season or calendar period.",
    "receivable_counts": "Counts are receivables as reported by the servicer. They were not verified as distinct loans or people. A measure is withheld for all three pools if any pool has fewer than 100 receivables in that group and month. Exact figures are public in the SEC filings.",
    "rounding": "Shares use unrounded values. Rounded parts need not add up to a rounded total."}
BALANCE_NOTES = {
    "remaining_balance": "The balance falls through payments, charge-offs, repurchases and removals that the certificates call “Collateral Takeout & Unwinds”. Over pool ages 1 to 23 these removals equal 1.2%, 0.7% and 0.9% of the original balance of Bridgecrest 2024-1, 2024-3 and 2025-1. No document reviewed explains them. A lower share does not show faster repayment."}
LATE_NOTES = {
    "servicing_policy": "The servicer says it modified its written servicing policy in January 2024 and July 2024. It states that this “did not result in any material modifications to the servicer’s servicing practices” and does not say what was changed. These dates are pool ages 1 and 7 for Bridgecrest 2024-1, age 1 for Bridgecrest 2024-3, and before the cutoff of Bridgecrest 2025-1. The same contract terms do not show the same servicing. Differences can reflect servicing as well as payment behavior.",
    "extension_limits": "The prospectuses of Bridgecrest 2024-1 and 2024-3 state numeric limits on payment extensions. The Bridgecrest 2025-1 prospectus does not. An extension can take a receivable out of a delinquency group, so lower delinquency does not by itself show better payment. The certificates also report monthly extension totals. This report does not use them."}
LOSS_NOTES = {
    "gross_charge_offs": "Servicer-reported gross charge-offs for the calendar month, before recoveries. Whether reversed charge-offs are already deducted could not be verified for these months. The pools share contractual charge-off terms, but no document shows that the servicer applied them in the same way over time. The servicer modified its written policy in January 2024 and July 2024 without saying what was changed. Read each pool on its own."}

# Every other AEGIS report that names one of these pools, as it was when its values were compared with this one. A changed or a
# new one has to be looked at first. Read on 2026-12-29: none of them states a value for the pool ages 1 to 4.
ASSESSED = {
    "auto-confirmation.json": "a2cee8f4d65d08a8010a1d06cb8f6d612431bd38bef8557bc8f43f359841483c",
    "auto-exeter.json": "0261432f05a797f5d44cc91c102f345844cfbf7772294e04f2bf2f86ddc1fe87",
    "auto-external.json": "075bac98ad794d16316d24d85b03620a4275d341080454192417895af11f9b54",
    "auto-holdout.json": "0032fcb183ba227cf2c103df548ae496b3beb4b4bfdf96910c836d074f754e2b",
    "auto-monotone.json": "5ff99d26d71eaa26625daf5b7b35a70abfacd6414dbc9120bb697b6f9adbe971",
    "auto-recalibration.json": "0c19e75888f2c2e16ee02d4c0f9bd38d038a9972c8d2952a4cf3c094c8aa369d",
    "auto-sponsor.json": "96765a4b131b952433327aae532d4855cdae0379b626e1c01165c030c27fd0d3",
    "auto-transfer.json": "9e75abe0f2ac422f8d68e6d053ca5b3b6ef67cb9b1c7342037c7d5e73c2a880c",
    "auto-transport.json": "fc55a9335e3fe64519885a32d42b67f69c23eb1ef53489656e7e20fa5bea72d0",
    "bridgecrest-2024-1-pilot.json": "20998dc8be776326f09b5bd22e6fa28cf502a09fcb3bf7d2954042e60ef1285c",
    "early-warning/2026-12-forecast.json": "09e0512482a31bda019a7094a79fff376333a90f6a5777af9fbc47a1be5d9b5e",
    "early-warning/2027-01-forecast.json": "7388318fe19d4f5562387292960de071d0a662522713eb1146341ddffdf38f60",
    "portfolio-auto.json": "a996d0e62051ef2e114f3f6a36502d23c71a241924cca9877db2e4222416cd8d",
    "portfolio-concentration.json": "ce49bcf25ecc30e0ab4dc5fbcb1130460fed16eac198786cae23c288d8d7b527",
    "recorded-auto-replays.json": "e60444d481df1407e4d4491748de4bdb3ff9a19930f43172baeff25d77ab9773",}


class NotVerified(Refusal):
    """The privacy audit did not establish its result."""


class Part(NamedTuple):
    """Exact values behind one group: its amount, its receivables and the balance its share divides by."""
    amount: Decimal
    receivables: int
    base: Decimal


def pool_age(pool, month):
    """Months since the cutoff date."""
    year, number = map(int, month.split("-"))
    return (year - pool.cutoff.year) * 12 + number - pool.cutoff.month


def month_at(pool, age):
    year, number = divmod(pool.cutoff.year * 12 + pool.cutoff.month - 1 + age, 12)
    return f"{year}-{number + 1:02}"


def words(group):
    """days_61_90 -> 61-90 days, days_61_plus -> 61+ days."""
    return group.replace("days_", "").replace("_plus", "+").replace("_", "-") + " days" if group.startswith("days") else group.replace("_", " ")


def load(archive):
    """Pool -> month -> record of every certificate. The whole archive has to be sound, also outside the compared months."""
    try:
        content = (archive / MANIFEST).read_bytes()
    except OSError:
        raise Refusal("source manifest cannot be read") from None
    if hashlib.sha256(content).hexdigest() != APPROVED_MANIFEST:
        raise Refusal("source manifest is not the approved one")
    found, result = sources(archive, POOLS), {}
    for pool in POOLS:
        records, stopped = read_pool(pool, found, POOLS)
        for month, reason in stopped.items():
            raise Refusal(f"{pool.name} {month}: {reason}")
        for month, check, difference in reconcile(pool, records):
            if difference != 0:
                raise Refusal(f"{pool.name} {month} {check}: does not reconcile")
        result[pool.name] = records
    return result


def measures(records):
    """Pool -> pool age -> group -> exact values. Balances are of the month end, charge-offs of the calendar month."""
    result = {}
    for pool in POOLS:
        months = {}
        for month, record in records[pool.name].items():
            age = pool_age(pool, month)
            if age not in AGES:
                continue
            if record["period_number"].value != age:
                raise Refusal(f"{pool.name} {month}: period number is not the pool age")
            (opening, _), (closing, count), (original, _), (loss, lost), first, second, third = (
                (printed(record, line, 0), None if line == 14 else printed(record, line, 1)) for line in (1, 9, 14, 8, 51, 52, 53))
            if not (opening and closing and original):
                raise Refusal(f"{pool.name} {month}: balance is zero")
            months[age] = {"pool": Part(closing, count, original), "days_31_60": Part(*first, closing), "days_61_90": Part(*second, closing),
                           "days_91_120": Part(*third, closing), "days_61_plus": Part(second[0] + third[0], second[1] + third[1], closing),
                           LOSS: Part(loss, lost, opening)}
        if list(months) != list(AGES):
            raise Refusal(f"{pool.name}: pool ages are not complete")
        result[pool.name] = months
    return result


def exchange(records):
    """Pool -> pool age -> amount and receivables that left the pool through payment or charge-off in the month (lines 5 and 8)."""
    return {pool.name: {pool_age(pool, month): tuple(printed(record, 5, unit) + printed(record, 8, unit) for unit in (0, 1))
                        for month, record in records[pool.name].items() if pool_age(pool, month) in AGES} for pool in POOLS}


def earlier():
    """Exact numbers of receivables in other AEGIS reports, by pool and pool age, and the compared ages at which one exists.

    At such an age a rounded number here would show almost exactly how many receivables the earlier report leaves out.
    """
    found = {}
    try:
        for path in sorted(REPORTS.rglob("*.json")):
            name = path.relative_to(REPORTS).as_posix()
            if name == REPORT.name or name.startswith("early-warning/evidence/"):  # SEC lists of filings, no values
                continue
            content = path.read_bytes().replace(b"\r\n", b"\n")
            text = re.sub(r"Santander Drive 20\d\d-\d\b", "", content.decode())  # another sponsor with the same numbers
            pools = set(re.findall(r"\b(?:2024-1|2024-3|2025-1)\b", text)) | ({"unnamed"} if "Bridgecrest" in text else set())
            if name in ASSESSED:
                if hashlib.sha256(content).hexdigest() != ASSESSED[name]:
                    raise Refusal("an earlier report changed and has to be assessed again")
                found[name] = json.loads(content)
            elif pools:
                months = re.findall(r"\b20\d\d-\d\d\b", text)  # the monthly forecasts go on until June 2027
                if name.split("/")[0] != "early-warning" or "2024-3" in pools or "2025-1" in pools or min(months, default="") < "2026-01":
                    raise Refusal("a report on these pools has not been assessed")
    except Refusal:
        raise
    except (OSError, ValueError):
        raise Refusal("an earlier report cannot be read") from None
    if set(found) != set(ASSESSED):
        raise Refusal("an earlier report cannot be read")
    ages = {pool.name: lambda month, pool=pool: pool_age(pool, month) for pool in POOLS}
    counts = {(row["pool"], ages[row["pool"]](row["anchor"])): row["positive_balance"] for row in found["auto-transfer.json"]["evaluations"]}
    start = found["portfolio-auto.json"]["monthly"][0]
    counts["2024-1", ages["2024-1"](start["month"])] = start["active_loans"]
    # The Bridgecrest calibration of auto-sponsor.json gives one exact total for February and March 2026 of Bridgecrest 2024-3.
    overlap = {age for _, age in counts} | {ages["2024-3"](month) for month in ("2026-02", "2026-03")}
    return counts, sorted(overlap & set(AGES))


def check_takeout(records):
    """The note on the remaining balance states these shares, so they are computed again."""
    for pool in POOLS:
        months = [record for month, record in records[pool.name].items() if pool_age(pool, month) in AGES]
        if sum(printed(record, 3, 1) for record in months) < MINIMUM:
            raise Refusal(f"{pool.name}: takeout covers fewer receivables than the minimum")
        if half_up(sum(printed(record, 3, 0) for record in months) * 100, pool.original_balance, SHARE) != TAKEOUT[pool.name]:
            raise Refusal(f"{pool.name}: takeout share differs from the approved note")


def withheld(exact):
    """Group -> pool ages at which any pool has fewer receivables than the minimum. The two parts of 61+ go together."""
    result = {}
    for age in AGES:
        small = {group for months in exact.values() for group, part in months[age].items() if part.receivables < MINIMUM}
        if small & {*PARTS, "days_61_plus"}:
            small |= set(PARTS)
        for group in small:
            result.setdefault(group, []).append(age)
    return result


def half_up(numerator, denominator, step):
    """The quotient to the nearest multiple of step, ties up. Fractions keep it exact, a Decimal quotient is already rounded."""
    step = Decimal(step)
    return floor(Fraction(numerator) / Fraction(denominator) / Fraction(step) + Fraction(1, 2)) * step


def millions(amount):
    return float(half_up(amount, 1, BALANCE) / 10 ** 6)


def percent(part):
    return float(half_up(part.amount * 100, part.base, SHARE))


def receivables(part):
    return int(half_up(part.receivables, 1, COUNT))


def cell(part):
    return {"balance_usd_millions": millions(part.amount), "share_percent": percent(part), "receivables": receivables(part)}


def build(exact):
    """The report. Stops unless the data calls for exactly the approved list of withheld groups."""
    found = withheld(exact) | {POOL_COUNT: earlier()[1]}
    for group in ("pool", *LATE, LOSS, POOL_COUNT):
        for age in AGES:
            if (age in found.get(group, [])) != (age in WITHHELD.get(group, [])):
                raise Refusal(f"age {age} {words(group)}: withheld months differ from the approved list")

    def months(pool, fill):
        return {"pool": f"Bridgecrest {pool.name}",
                "months": [{"pool_age": age, "month": month_at(pool, age), **fill(age, exact[pool.name][age])} for age in AGES]}

    def balance(age, month):
        part = month["pool"]
        return {"balance_usd_millions": millions(part.amount), "remaining_share_percent": percent(part),
                "receivables": None if age in WITHHELD[POOL_COUNT] else receivables(part)}

    def late(age, month):
        return {group: None if age in WITHHELD.get(group, []) else cell(month[group]) for group in LATE}

    def loss(age, month):
        part, hidden = month[LOSS], age in WITHHELD[LOSS]
        return {"amount_usd_millions": None if hidden else millions(part.amount), "share_of_opening_balance_percent": None if hidden else percent(part)}

    return frame(*([months(pool, fill) for pool in POOLS] for fill in (balance, late, loss)))


def frame(balances, late, losses):
    """Everything in the report except the values."""
    return {
        "report_id": "pool-comparison",
        "source": "Monthly servicer certificates (Form 10-D, Exhibit 99.1) on SEC EDGAR",
        "source_manifest_sha256": APPROVED_MANIFEST,
        "unit": "receivable",
        "currency": "USD",
        "minimum_receivables": MINIMUM,
        "rounding": {"receivables": COUNT, "balance_usd_millions": 0.1, "share_percent": 0.1, "ties": "up"},
        "notes": dict(NOTES),
        "withheld": {group: list(ages) for group, ages in WITHHELD.items()},
        "pool_balance": {"basis": "Last day of the collection period", "notes": dict(BALANCE_NOTES), "pools": balances},
        "delinquency": {"basis": "Last day of the collection period", "notes": dict(LATE_NOTES), "pools": late},
        "gross_charge_offs": {"basis": "Calendar month of the collection period", "notes": dict(LOSS_NOTES), "pools": losses}}


def is_step(value):
    return type(value) is float and value >= 0 and round(value, 1) == value


def is_share(value):
    return is_step(value) and value <= 100


def is_count(value):
    return type(value) is int and value >= MINIMUM and value % COUNT == 0


def fits(value, rule):
    if isinstance(rule, dict):
        return type(value) is dict and list(value) == list(rule) and all(fits(value[key], rule[key]) for key in rule)
    if isinstance(rule, list):
        return type(value) is list and len(value) == len(rule) and all(map(fits, value, rule))
    return rule(value) if callable(rule) else type(value) is type(rule) and value == rule


def validate(report):
    """Every key, text, month and gap is fixed. Only numbers in rounded form are free."""
    group = {"balance_usd_millions": is_step, "share_percent": is_share, "receivables": is_count}
    rules = ([], [], [])
    for pool in POOLS:
        rows = ([], [], [])
        for age in AGES:
            head, hidden = {"pool_age": age, "month": month_at(pool, age)}, {name for name, ages in WITHHELD.items() if age in ages}
            rows[0].append(head | {"balance_usd_millions": is_step, "remaining_share_percent": is_share,
                                   "receivables": None if POOL_COUNT in hidden else is_count})
            rows[1].append(head | {name: None if name in hidden else group for name in LATE})
            rows[2].append(head | ({"amount_usd_millions": None, "share_of_opening_balance_percent": None} if LOSS in hidden else
                                   {"amount_usd_millions": is_step, "share_of_opening_balance_percent": is_share}))
        for rule, months in zip(rules, rows):
            rule.append({"pool": f"Bridgecrest {pool.name}", "months": months})
    if not fits(report, frame(*rules)):
        raise Refusal("report does not match the fixed schema")


def count_range(count):
    """Smallest and largest number of receivables behind a published count."""
    return max(MINIMUM, count - COUNT // 2), count + COUNT // 2 - 1


def check_changes(exact, report):
    """Stop if the number of receivables of a pool changes, or may change, by fewer than the minimum between any two months.

    May: by the ranges behind the published numbers and the exact numbers at the cutoff date and in earlier AEGIS reports.
    """
    counts, _ = earlier()
    for pool in POOLS:
        months = next(p for p in report["pool_balance"]["pools"] if p["pool"] == f"Bridgecrest {pool.name}")["months"]
        start = {0: (pool.original_receivable_count,) * 2}
        true = start | {age: (month["pool"].receivables,) * 2 for age, month in exact[pool.name].items()}
        known = start | {row["pool_age"]: count_range(row["receivables"]) for row in months if row["receivables"] is not None}
        known |= {age: (count, count) for (name, age), count in counts.items() if name == pool.name}
        for values, verb in ((true, "changes"), (known, "may change")):
            for before, age in combinations(sorted(values), 2):
                low, high = values[before][0] - values[age][1], values[before][1] - values[age][0]
                if low < MINIMUM and high > -MINIMUM:
                    raise Refusal(f"{pool.name} age {age}: receivable count {verb} by fewer than the minimum")


def alternatives(exact, pool, age, group):
    """Two other complete sets of values: the group is empty in the first and has at least the minimum in the second.

    A wide range is no proof that a reader cannot find a value, because a reader may know more than the range uses. Two sets
    that both give the published report are one: nothing in the report can tell them apart. Neither says what is likely.
    """
    month = exact[pool][age]
    nothing = month["pool"]._replace(amount=Decimal(0), receivables=0)
    if group in PARTS and age not in WITHHELD["days_61_plus"]:  # 61+ is published, so its parts can only be exchanged
        counterpart = PARTS[1 - PARTS.index(group)]
        few, many, others = {group: nothing, counterpart: month["days_61_plus"]}, {group: month["days_61_plus"], counterpart: nothing}, {}
    else:
        average = (month["pool"].amount / month["pool"].receivables).quantize(Decimal("0.01"))
        some = month["pool"]._replace(amount=average * MINIMUM, receivables=MINIMUM)
        names = (LOSS,) if group == LOSS else (*PARTS, "days_61_plus")
        few = dict.fromkeys(names, nothing)
        many = few | {group: some} | ({} if group == LOSS else {"days_61_plus": some, PARTS[0] if group == "days_61_plus" else group: some})
        others = few  # the group is withheld because it is small in some pool, and here that is another one

    def world(own, rest):
        result = {name: dict(months) for name, months in exact.items()}
        for name in result:
            changed = own if name == pool else rest
            result[name][age] = result[name][age] | {key: part._replace(base=exact[name][age][key].base) for key, part in changed.items()}
        return result
    return world(few, {}), world(many, others)


def consistent(exact, room, world):
    """Stop unless a set of values differs in withheld groups only and could stand on certificates that add up."""
    for pool in POOLS:
        for age in AGES:
            true, month, place = exact[pool.name][age], world[pool.name][age], f"{pool.name} age {age}"
            left = [room[pool.name][age][unit] - month[LOSS][unit] for unit in (0, 1)]  # payments, once the charge-offs are taken out
            second, third, plus = (month[group] for group in (*PARTS, "days_61_plus"))
            sound = (all(month[group] == true[group] for group in true if age not in WITHHELD.get(group, []))
                     and all(part.receivables >= 0 and part.amount >= 0 and (part.receivables == 0) == (part.amount == 0) for part in month.values())
                     and all(second[unit] + third[unit] == plus[unit] and month["days_31_60"][unit] + plus[unit] <= month["pool"][unit] for unit in (0, 1))
                     and min(left) >= 0)
            if not sound:
                raise Refusal(f"{place}: alternative breaks an identity of the certificate")


def audit(exact, room, report):
    """Stop if a published value stands on too few receivables or if a withheld one can be derived. Returns what was covered."""
    covered = []
    for pool in POOLS:
        name = f"Bridgecrest {pool.name}"
        balance, late, loss = (next(p for p in report[s]["pools"] if p["pool"] == name)["months"] for s in ("pool_balance", "delinquency", LOSS))
        for age in AGES:
            month = exact[pool.name][age]
            shown = {"pool", *(group for group in LATE if late[age - 1][group] is not None)}
            shown |= {LOSS} if any(loss[age - 1][key] is not None for key in ("amount_usd_millions", "share_of_opening_balance_percent")) else set()
            for group in ("pool", *LATE, LOSS):
                alone = group in PARTS and not shown >= set(PARTS)
                if group in shown and (month[group].receivables < MINIMUM or alone):
                    raise Refusal(f"{pool.name} age {age} {words(group)}: published with fewer than the minimum or without its counterpart")
            groups = [count_range(late[age - 1][group]["receivables"])[1] for group in ("days_31_60", "days_61_plus") if group in shown]
            whole = balance[age - 1]["receivables"]
            least = month["pool"].receivables if whole is None else count_range(whole)[0]
            if least - sum(groups) < MINIMUM:
                raise Refusal(f"{pool.name} age {age}: fewer than the minimum may remain outside the published groups")
    check_changes(exact, report)
    consistent(exact, room, exact)
    for pool in POOLS:
        for group in (*PARTS, "days_61_plus", LOSS):
            for age in WITHHELD[group]:
                worlds = alternatives(exact, pool.name, age, group)
                few, many = (world[pool.name][age][group] for world in worlds)
                try:
                    for world in worlds:
                        consistent(exact, room, world)
                        if build(world) != report:
                            raise Refusal("another report")
                    enough = few.receivables < MINIMUM <= many.receivables and many.receivables - few.receivables >= MINIMUM and many.amount - few.amount >= NARROW
                except Refusal:
                    enough = False
                if not enough:
                    raise Refusal(f"{pool.name} age {age} {words(group)}: no alternative shows that the group cannot be derived")
                covered.append((pool.name, age, group))
    return covered


def tally(report):
    """Numbers of published and of withheld values."""
    values = [value for pool in report["pool_balance"]["pools"] for row in pool["months"] for value in list(row.values())[2:]]
    for pool in report["delinquency"]["pools"]:
        for row in pool["months"]:
            for group in LATE:
                values += [None] * 3 if row[group] is None else row[group].values()
    values += [value for pool in report[LOSS]["pools"] for row in pool["months"] for value in list(row.values())[2:]]
    return len(values) - values.count(None), values.count(None)


def encode(report):
    return (json.dumps(report, indent=2, allow_nan=False) + "\n").encode()


def run(archive):
    """The report and its bytes. Every check has passed when they are returned."""
    records = load(archive)
    exact = measures(records)
    check_takeout(records)
    try:
        report = build(exact)
        validate(report)
        audit(exact, exchange(records), report)
        return report, encode(report)
    except Refusal as error:
        raise NotVerified(str(error)) from None
    except Exception:  # a traceback would show values
        raise NotVerified("privacy audit did not finish") from None


def save(content):
    """Replace the report in one step, so that a failure leaves the earlier file as it was."""
    partial = REPORT.with_name(REPORT.name + ".partial")
    try:
        partial.write_bytes(content)
        os.replace(partial, REPORT)
    except OSError:
        raise Refusal("report cannot be written") from None
    finally:
        partial.unlink(missing_ok=True)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        """The usual message repeats the arguments, and these can be a local path."""
        self.exit(2, "Wrong command line. Use --archive FOLDER and, to compare only, --check.\n")


def main(arguments=None):
    """Printed are only pools, months, names of groups and checks, fixed reasons, the number of values and the SHA-256 of the report."""
    parser = Parser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, metavar="FOLDER", help="Folder that holds " + MANIFEST)
    parser.add_argument("--check", action="store_true", help="Compare with the saved report and write nothing")
    args = parser.parse_args(arguments)
    try:
        report, content = run(args.archive)
        if args.check:
            try:
                saved = REPORT.read_bytes()
            except OSError:
                raise Refusal("saved report cannot be read") from None
            if saved != content:
                raise Refusal("rebuild differs from the saved report")
        else:
            save(content)
        published, hidden = tally(report)
        print(f"{published} values published, {hidden} withheld")
        print(f"{'Rebuild matches' if args.check else 'Created'} {REPORT.name}, SHA-256 {hashlib.sha256(content).hexdigest()}")
    except NotVerified as error:
        print(f"NOT VERIFIED {error}")
        raise SystemExit(1) from None
    except Refusal as error:
        print(f"STOP {error}")
        raise SystemExit(1) from None
    except Exception:  # a traceback would show local paths
        print("STOP unexpected error")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
