"""The recorded study around the early warning rules. docs/early-warning.md decides, this file only carries it out.

lock       list the SHA-256 of every file that decides a number, once, after the text is no longer a draft
stamp      send the SHA-256 of the lock or of one forecast to an RFC 3161 authority and keep the proof
forecast   record the forecast of one planned month, once, from five reports that the SEC pages prove
outcome    record the actual rate of a month whose forecast was stamped after its inputs and before the report
evaluate   rebuild every recorded month and apply the success criterion
rehearse   show an earlier month. It is no part of the test and is never recorded

Each report needs its two official pages in reports/early-warning/evidence. Nothing here downloads anything. No record holds a loan or a delinquency group's rate.
"""
import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import early_warning as rules
import early_warning_sources as sources
import early_warning_stamp as stamping
import portfolio_auto as portfolio

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/raw"
RECORDS = "reports/early-warning"
EVIDENCE = RECORDS + "/evidence"
LOCK = "benchmarks/early_warning_lock.json"
LOCKED = ("benchmarks/early_warning.py", "benchmarks/early_warning_plan.json", "benchmarks/early_warning_plan.sha256",
          "benchmarks/early_warning_run.py", "benchmarks/early_warning_sources.py", "benchmarks/early_warning_stamp.py", "benchmarks/portfolio_auto.py", "benchmarks/auto_panel.py", "benchmarks/auto_transfer_sources.json",
          "docs/early-warning.md", "reports/early-warning/.gitattributes", "tests/test_early_warning.py",
          "tests/test_early_warning_run.py")
DRAFT = "**Draft, not locked.**"
PINNED = {source["month"]: source for source in json.loads(portfolio.MANIFEST.read_bytes())[portfolio.POOL]}
REHEARSALS = tuple(f"2026-{number:02}" for number in range(7, 12))
GIT_OPENSSL = Path(os.environ.get("ProgramFiles", "")) / "Git/usr/bin/openssl.exe"
OPENSSL = shutil.which("openssl") or str(GIT_OPENSSL)


utc, month_end = sources.utc, sources.month_end


def encode(record):
    return (json.dumps(record, indent=2, default=str, allow_nan=False) + "\n").encode()


def write_new(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(encode(record))
    return path


def place(month, kind):
    return ROOT / RECORDS / f"{month}-{kind}.json"


# Lock

def digests():
    return {name: portfolio.digest(ROOT / name) for name in LOCKED}


def lock():
    if (ROOT / LOCK).exists():
        raise ValueError("The rules are already locked")
    if DRAFT in (ROOT / "docs/early-warning.md").read_text(encoding="utf-8"):
        raise ValueError("The text still calls itself a draft")
    return write_new(ROOT / LOCK, dict(rule_id=rules.PLAN["rule_id"], files=digests()))


def locked():
    """Time of the lock, after checking every locked file and the timestamp."""
    if not (ROOT / LOCK).exists():
        raise ValueError("The rules are not locked yet")
    kept, now = json.loads((ROOT / LOCK).read_bytes())["files"], digests()
    changed = sorted(name for name in {*kept, *now} if kept.get(name) != now.get(name))
    if changed:
        raise ValueError("Locked files changed: " + ", ".join(changed))
    return stamping.moment(ROOT / LOCK, OPENSSL)


# Exhibits

def exhibit(month):
    return DATA / ("auto-transfer/" + portfolio.CIK if month in PINNED else "early-warning") / f"{month}.xml"


def source(month):
    """The report of a month as its official pages describe it, with the digest of the local exhibit."""
    entry = sources.verify(ROOT / EVIDENCE / month, month)
    path = exhibit(month)
    if not path.is_file():
        raise ValueError(f"The exhibit for {month} is missing")
    entry["sha256"] = portfolio.digest(path)
    if month in PINNED:
        pinned = PINNED[month]
        if entry["sha256"] != pinned["sha256"]:
            raise ValueError(f"Source fingerprint mismatch for {month}")
        if (any(entry[key] != pinned[key] for key in ("accession", "filed"))
                or entry["url"].split("/")[-2:] != pinned["url"].split("/")[-2:]):
            raise ValueError(f"The official pages for {month} disagree with the pinned source list")
    return entry


def load(months):
    """Verified loans by month. Every later report must list the loans of the last pinned report of this pool."""
    def read(month):
        source(month)
        return {key: rules.Loan(balance=loan.balance, days=loan.days, charged=loan.charged)
                for key, loan in portfolio.read(exhibit(month), month_end(month)).items()}

    result = {month: read(month) for month in months}
    later = [month for month in months if month not in PINNED]
    if later:
        last = max(PINNED)
        pool = set(result[last] if last in result else read(last))
        if any(set(result[month]) != pool for month in later):
            raise ValueError("The later reports do not list the loans of this pool")
    return result


def newest_month():
    """Latest month named by any file in the folders for reports and official pages of this pool."""
    folders = (DATA / "early-warning", DATA / "auto-transfer" / portfolio.CIK, ROOT / EVIDENCE)
    names = [re.match(r"\d{4}-\d\d", path.name) for folder in folders for path in folder.rglob("*")]
    return max((name.group() for name in names if name), default="")


# Records

def inputs(month):
    """The five report months behind the forecast of an outcome month."""
    first = rules.PLAN["history_periods"] - 1 + 2 * rules.PLAN["horizon_months"]
    return [rules.shift(month, step) for step in range(-first, 1 - rules.PLAN["horizon_months"])]


def forecast_record(month, recorded_utc):
    """recorded_utc is a note of the local clock and proves nothing. Only the timestamp does."""
    months = inputs(month)
    result = rules.forecast(load(months), months[-1])
    return dict(kind="forecast", rule_id=rules.PLAN["rule_id"], lock_sha256=portfolio.digest(ROOT / LOCK),
                recorded_utc=recorded_utc, **result, warning=rules.warns(result["B"], result["C"]),
                sources=[source(name) for name in months])


def record_forecast(month, now):
    if month not in rules.OUTCOME_MONTHS:
        raise ValueError("Not a planned outcome month")
    locked()
    if place(month, "forecast").exists():
        raise ValueError("This forecast is already recorded")
    if newest_month() >= month:
        raise ValueError("The outcome report or a later one is already on this computer")
    record = forecast_record(month, utc(now))
    if any(sources.names_report(ROOT / EVIDENCE / name, month) for name in inputs(month)):
        raise ValueError("The submissions list already names the outcome report")
    require_accepted(record, now, "A source report was not accepted yet")
    return write_new(place(month, "forecast"), record)


def require_accepted(record, moment, message):
    """All five reports, strictly before the moment."""
    accepted = [sources.listed_instant(entry["accepted_utc"]) for entry in record["sources"]]
    if len(accepted) != len(inputs(record["outcome_month"])) or max(accepted) >= moment:
        raise ValueError(message)


def rebuilt_forecast(month):
    """The stored forecast after rebuilding it from the reports and their official pages."""
    path = place(month, "forecast")
    if not path.exists():
        raise ValueError(f"No forecast for {month}")
    stored = json.loads(path.read_bytes())
    if path.read_bytes() != encode(forecast_record(month, stored["recorded_utc"])):
        raise ValueError(f"The forecast for {month} differs from its rebuild")
    return stored


def stamp_forecast(month, roots, now):
    """Ask for a timestamp only if the forecast still holds, then apply every rule for its time."""
    lock_moment = locked()
    require_accepted(rebuilt_forecast(month), now, "A source report was not accepted yet")
    stamping.stamp(place(month, "forecast"), roots, OPENSSL)
    return stamped_forecast(month, lock_moment)[1]


def stamped_forecast(month, lock_moment):
    """The rebuilt forecast with the time of its proof, which lies after the lock and after all five reports."""
    forecast = rebuilt_forecast(month)
    moment = stamping.moment(place(month, "forecast"), OPENSSL)
    if moment <= lock_moment:
        raise ValueError(f"The forecast for {month} was not stamped between the lock and the report")
    require_accepted(forecast, moment, f"Not every source report for {month} was accepted before the timestamp")
    return forecast, moment


def outcome_record(month, lock_moment):
    forecast, moment = stamped_forecast(month, lock_moment)
    report = source(month)
    accepted = sources.listed_instant(report["accepted_utc"])
    if moment >= accepted:
        raise ValueError(f"The forecast for {month} was not stamped between the lock and the report")
    anchor = forecast["anchor_month"]
    result = rules.actual(load([anchor, month]), anchor)
    return dict(kind="outcome", rule_id=rules.PLAN["rule_id"], outcome_month=month, actual=result["rate"],
                amount_not_reported=result["amount_not_reported"], high_loss=rules.warns(Decimal(forecast["B"]), result["rate"]),
                forecast_sha256=portfolio.digest(place(month, "forecast")), forecast_stamped_utc=utc(moment),
                outcome_accepted_utc=utc(accepted),
                forecast_before_outcome_month=utc(moment) < f"{month}-01T00:00:00Z", sources=[report])


def record_outcome(month):
    lock_moment = locked()
    if place(month, "outcome").exists():
        raise ValueError("This outcome is already recorded")
    return write_new(place(month, "outcome"), outcome_record(month, lock_moment))


def evaluate():
    lock_moment, rows = locked(), []
    for month in rules.OUTCOME_MONTHS:
        path = place(month, "outcome")
        if not path.exists():
            continue
        record = outcome_record(month, lock_moment)
        if path.read_bytes() != encode(record):
            raise ValueError(f"The outcome for {month} differs from its rebuild")
        forecast = json.loads(place(month, "forecast").read_bytes())
        rows.append(dict({rule: Decimal(forecast[rule]) for rule in rules.RULES}, outcome_month=month,
                         **{key: record[key] for key in ("actual", "amount_not_reported", "forecast_before_outcome_month")},
                         history_amounts_not_reported=forecast["history_amounts_not_reported"]))
    return rules.evaluate(rows)


def rehearse(month):
    if month not in REHEARSALS:
        raise ValueError("Only July to November 2026 can be rehearsed")
    lock_moment = locked()
    if not place(rules.OUTCOME_MONTHS[0], "forecast").exists():
        raise ValueError("The first forecast comes before any rehearsal")
    stamped_forecast(rules.OUTCOME_MONTHS[0], lock_moment)
    source(month)
    anchor, months = inputs(month)[-1], load([*inputs(month), month])
    return dict(kind="rehearsal, not part of the test", **rules.forecast(months, anchor), actual=rules.actual(months, anchor))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["lock", "stamp", "forecast", "outcome", "evaluate", "rehearse"])
    parser.add_argument("--month", help="outcome month as YYYY-MM. Without it, stamp means the lock")
    parser.add_argument("--roots", type=Path, help="certificate bundle that holds the pinned root, for stamp")
    args = parser.parse_args()
    if args.action in ("forecast", "outcome", "rehearse") and not args.month or args.action == "stamp" and not args.roots:
        parser.error("This action needs --month, and stamp needs --roots")
    if args.action == "lock":
        result = lock()
    elif args.action == "stamp":
        result = utc(stamp_forecast(args.month, args.roots, datetime.now(timezone.utc)) if args.month
                     else stamping.stamp(ROOT / LOCK, args.roots, OPENSSL))
    elif args.action == "forecast":
        result = record_forecast(args.month, datetime.now(timezone.utc))
    elif args.action == "outcome":
        result = record_outcome(args.month)
    else:
        result = json.dumps(evaluate() if args.action == "evaluate" else rehearse(args.month), indent=2, default=str)
    print(result)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
