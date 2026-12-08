"""Audit the Taiwan Banking Bureau monthly card CSV and report one observation month."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .audit import atomic_write

# Constants derived from the dataset structure, not specific paths
FIELDS = {
    "cards_in_circulation": "流通卡數-張",
    "active_cards": "有效卡數-張",
    "revolving_balance": "循環信用餘額-新臺幣百萬元",
}
UNITS = {
    "cards_in_circulation": "cards",
    "active_cards": "cards",
    "revolving_balance": "TWD million",
}
IDENTITY = ["年", "月-期底", "機構類型名稱", "機構名稱"]
SOURCE = "https://data.gov.tw/dataset/45209"
PUBLISHER = "Financial Supervisory Commission, Banking Bureau, Taiwan"
LICENSE = "Open Government Data License, version 1.0"
REFERENCE = Path("data/reference/fsc45209.csv.gz")


class UnknownMonth(ValueError):
    pass


def report_with_months(raw: bytes, month: Optional[str] = None) -> Tuple[Dict, List[str]]:
    """Processes raw CSV bytes to extract summary and list of periods."""
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    headers = reader.fieldnames or []
    required = {*IDENTITY, *FIELDS.values()}

    if not required.issubset(headers) or len(set(headers)) != len(headers):
        raise ValueError("Missing or duplicate FSC CSV header")

    groups = defaultdict(list)
    issues = []
    periods = set()
    count = 0
    for row in reader:
        count += 1
        line = reader.line_num
        year, end_month, kind, name = (row[k] for k in IDENTITY)

        if None in row or None in row.values():
            issues.append({"line": line, "reason": "column_count"})
            continue

        if not re.fullmatch(r"[0-9]{3}", year) or not re.fullmatch(r"0[1-9]|1[0-2]", end_month):
            issues.append({"line": line, "reason": "invalid_period", "raw_period": [year, end_month]})
            continue

        period = f"{1911 + int(year)}-{end_month}"
        periods.add(period)

        if not kind.strip() or not name.strip():
            issues.append({"line": line, "reason": "missing_institution", "period": period})
            continue

        groups[period, kind.strip(), name.strip()].append((line, row))

    if not periods:
        raise ValueError("No valid observation month")

    selected = max(periods) if month is None else month
    if selected not in periods:
        raise UnknownMonth(f"Month absent from source: {selected}")

    institutions = []
    accepted = 0
    for (period, kind, name), entries in sorted(groups.items()):
        if len(entries) > 1:
            for line, _ in entries:
                issues.append({"line": line, "reason": "duplicate_key", "period": period, "institution": name})
            continue

        line, row = entries[0]
        if any(not re.fullmatch(r"[0-9]+", row[column].strip()) for column in FIELDS.values()):
            issues.append({"line": line, "reason": "invalid_measure", "period": period, "institution": name})
            continue

        accepted += 1
        if period == selected:
            institutions.append({
                "institution": name, "institution_type": kind, "source_line": line,
                **{key: int(row[column]) for key, column in FIELDS.items()},
            })

    return {
        "source": SOURCE,
        "publisher": PUBLISHER,
        "license": LICENSE,
        "csv_sha256": hashlib.sha256(raw).hexdigest(),
        "first_observation_month": min(periods), "last_observation_month": max(periods),
        "observed_month_count": len(periods), "selected_observation_month": selected,
        "source_rows": count, "accepted_rows": accepted, "excluded_rows": len(issues),
        "units": UNITS, "institutions": institutions,
        "issues": sorted(issues, key=lambda issue: issue["line"]),
    }, sorted(periods, reverse=True)


def report(raw: bytes, month: Optional[str] = None) -> Dict:
    """Returns only the summary dictionary from the processed data."""
    summary, _ = report_with_months(raw, month)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=REFERENCE,
                        help="Official FSC CSV or gzip download. Defaults to the bundled reference copy.")
    parser.add_argument("--month", help="Observation month (YYYY-MM). Defaults to the latest month in the file.")
    parser.add_argument("--output", type=Path, help="Write the report to this path instead of standard output.")
    args = parser.parse_args()
    try:
        raw = args.source.read_bytes()
        if args.source.suffix == ".gz":
            raw = gzip.decompress(raw)
        summary, _ = report_with_months(raw, args.month)
    except (OSError, ValueError, EOFError, csv.Error) as error:
        parser.exit(1, f"Taiwan card report failed: {error}\n")
    payload = (json.dumps(summary, indent=2, allow_nan=False, ensure_ascii=False) + "\n").encode("utf-8")
    if args.output:
        atomic_write(args.output, payload)
    else:
        sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
