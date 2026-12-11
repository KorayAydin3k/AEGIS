"""Audit the Taiwan Banking Bureau monthly card CSV and report one observation month."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from collections import defaultdict
from pathlib import Path

SOURCE = "https://data.gov.tw/dataset/45209"
SNAPSHOT = Path("data/reference/fsc45209.csv.gz")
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


def report(raw: bytes, month: str | None = None) -> dict:
    summary, _ = report_with_months(raw, month)
    return summary


class UnknownMonth(ValueError):
    pass


def report_with_months(raw: bytes, month: str | None = None, *,
                       institution_key: tuple[str, str] | None = None) -> tuple[dict, list[str]]:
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

    history = []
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
        if (kind, name) == institution_key:
            history.append({"month": period, **{key: int(row[column]) for key, column in FIELDS.items()}})
        if period == selected:
            institutions.append({
                "institution": name, "institution_type": kind, "source_line": line,
                **{key: int(row[column]) for key, column in FIELDS.items()},
            })
    return {
        "source": SOURCE, "publisher": "Financial Supervisory Commission, Banking Bureau, Taiwan",
        "license": "Open Government Data License, version 1.0",
        "csv_sha256": hashlib.sha256(raw).hexdigest(),
        "first_observation_month": min(periods), "last_observation_month": max(periods),
        "observed_month_count": len(periods), "selected_observation_month": selected,
        "source_rows": count, "accepted_rows": accepted, "excluded_rows": len(issues),
        **({"history": history} if institution_key is not None else {}),
        "units": UNITS, "institutions": institutions,
        "issues": sorted(issues, key=lambda issue: issue["line"]),
    }, sorted(periods, reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="?", type=Path, default=SNAPSHOT, help="Official CSV or gzip snapshot")
    parser.add_argument("--month", help="Gregorian YYYY-MM (default: latest in the CSV)")
    args = parser.parse_args()
    try:
        raw = args.csv.read_bytes()
        if raw.startswith(b"\x1f\x8b"):
            raw = gzip.decompress(raw)
        result = report(raw, args.month)
    except (OSError, EOFError, ValueError, csv.Error) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
