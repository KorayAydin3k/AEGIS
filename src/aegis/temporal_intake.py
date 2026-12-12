"""Check account-month timing metadata before evaluating a later card cohort."""
import argparse
import csv
import json
from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path

FIELDS = ("account_key", "score_date", "inputs_available_on", "outcome_month", "label_finalized_on")


def parse_day(value: str) -> date:
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return day


def checked_rows(path: Path, as_of: date):
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames is None or sorted(rows.fieldnames) != sorted(FIELDS):
            raise ValueError("expected columns: " + ", ".join(FIELDS))
        for row in rows:
            try:
                if None in row or None in row.values():
                    raise ValueError("incorrect field count")
                key = row["account_key"].strip()
                score = parse_day(row["score_date"])
                if score.day != monthrange(score.year, score.month)[1] or score > as_of:
                    raise ValueError("expected a closed score month")
                if not key or (key, score) in seen:
                    raise ValueError("missing key or repeated account-month")
                seen.add((key, score))
                if parse_day(row["inputs_available_on"]) > score:
                    raise ValueError("input available after score date")
                horizon = score + timedelta(days=1)
                month = horizon.isoformat()[:7]
                if month <= "2005-10" or row["outcome_month"] != month:
                    raise ValueError("expected a later next-month outcome")
                finalized = row["label_finalized_on"]
                if finalized:
                    end = horizon.replace(day=monthrange(horizon.year, horizon.month)[1])
                    if not end <= parse_day(finalized) <= as_of:
                        raise ValueError("final label outside month-close and snapshot dates")
                yield (key, score.isoformat()), (month, bool(finalized))
            except (ValueError, OverflowError) as error:
                raise ValueError(f"line {rows.line_num}: {error}") from error
    if not seen:
        raise ValueError("expected at least one account-month")


def audit(path: Path, as_of: date) -> dict:
    return summarize_timing(checked_rows(path, as_of), as_of)


def summarize_timing(rows, as_of: date) -> dict:
    months = {}
    account_keys = set()
    repeated = set()
    for (key, _), (month, finalized) in rows:
        if key in account_keys:
            repeated.add(key)
        account_keys.add(key)
        counts = months.setdefault(month, {"accounts": 0, "final_labels": 0})
        counts["accounts"] += 1
        counts["final_labels"] += finalized
    return {"as_of": as_of.isoformat(), "unique_accounts": len(account_keys),
            "accounts_in_multiple_score_months": len(repeated),
            "outcome_months": dict(sorted(months.items()))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--as-of", type=parse_day, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.csv, args.as_of), indent=2))
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Temporal intake failed: {error}\n")
