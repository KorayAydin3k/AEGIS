"""Compare a later-cohort timing manifest with independently declared monthly counts."""
import argparse
from calendar import monthrange
import csv
import hashlib
import json
from pathlib import Path

from .temporal_intake import audit, parse_day


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate control field or month")
    return result


def month_number(value):
    day = parse_day(value + "-01")
    return day.year * 12 + day.month - 1


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def coverage(metadata, controls, as_of):
    if as_of.day != monthrange(as_of.year, as_of.month)[1]:
        raise ValueError("Use a month-end snapshot")
    raw = controls.read_bytes()
    spec = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(spec, dict) or set(spec) != {
        "sample", "source_release", "first_outcome", "last_outcome", "expected_accounts"
    }:
        raise ValueError("Invalid control fields")
    if spec["sample"] not in ("synthetic", "unverified"):
        raise ValueError("Unknown sample type")
    if not isinstance(spec["source_release"], str) or not spec["source_release"].strip():
        raise ValueError("Missing source release")
    first = month_number(spec["first_outcome"])
    last = month_number(spec["last_outcome"])
    if not month_number("2005-10") < first <= last <= month_number(as_of.isoformat()[:7]) + 1:
        raise ValueError("Invalid later-cohort window")
    expected = spec["expected_accounts"]
    if not isinstance(expected, dict) or any(type(n) is not int or n < 0 for n in expected.values()):
        raise ValueError("Expected nonnegative integer counts")
    if sorted(map(month_number, expected)) != list(range(first, last + 1)):
        raise ValueError("Supply independent counts for every declared outcome month")
    before = fingerprint(metadata)
    timing = audit(metadata, as_of)
    if fingerprint(metadata) != before:
        raise ValueError("Manifest changed during inspection")
    observed = timing.pop("outcome_months")
    if observed.keys() - expected.keys():
        raise ValueError("Manifest includes months outside the declared window")
    rows = []
    for month, target in sorted(expected.items()):
        counts = observed.get(month, {})
        received, final = counts.get("accounts", 0), counts.get("final_labels", 0)
        if received != target:
            status = "missing_month" if not received else "count_mismatch"
        elif not target:
            status = "empty"
        elif month > as_of.isoformat()[:7]:
            status = "pending"
        elif final < received:
            status = "incomplete"
        else:
            status = "complete"
        rows.append(dict(outcome_month=month, expected=target, received=received,
                         final_labels=final, unresolved=received - final,
                         finalized_share=final / received if received else None, status=status))
    return dict(**timing, sample=spec["sample"], source_release=spec["source_release"],
                metadata_sha256=before, controls_sha256=hashlib.sha256(raw).hexdigest(),
                monthly=rows, counts_and_timing_complete=all(r["status"] == "complete" for r in rows),
                limitation="Counts and declared timing only. Population, input semantics, event equivalence "
                           "and permission require separate review. No model performance assessed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("controls", type=Path)
    parser.add_argument("--as-of", type=parse_day, required=True)
    args = parser.parse_args()
    try:
        result = coverage(args.metadata, args.controls, args.as_of)
    except (OSError, ValueError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Coverage audit failed: {exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    if not result["counts_and_timing_complete"]:
        raise SystemExit(2)
