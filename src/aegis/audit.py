"""Audit the published UCI 350 workbook without transforming its observations."""

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile

import xlrd

URL = "https://archive.ics.uci.edu/static/public/350/default+of+credit+card+clients.zip"
ARCHIVE_SHA = "56c885f84457f6680f8438f02bfcdac9579323d8a94465ee5f26e32baa727602"
WORKBOOK = "default of credit card clients.xls"
TARGET = "default payment next month"
STATUS_MONTH = {
    "PAY_0": "2005-09", "PAY_2": "2005-08", "PAY_3": "2005-07",
    "PAY_4": "2005-06", "PAY_5": "2005-05", "PAY_6": "2005-04",
}
BILLS = [f"BILL_AMT{i}" for i in range(1, 7)]
PAYMENTS = [f"PAY_AMT{i}" for i in range(1, 7)]
COLUMNS = ["ID", "LIMIT_BAL", "SEX", "EDUCATION", "MARRIAGE", "AGE",
           *STATUS_MONTH, *BILLS, *PAYMENTS, TARGET]
DOCUMENTED = {
    "SEX": {1, 2}, "EDUCATION": {1, 2, 3, 4}, "MARRIAGE": {1, 2, 3},
    **{name: {-1, *range(1, 10)} for name in STATUS_MONTH},
}


def atomic_write(path: Path, contents: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        tmp = Path(output.name)
    try:
        tmp.write_bytes(contents)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def verify_archive(contents: bytes) -> None:
    if hashlib.sha256(contents).hexdigest() != ARCHIVE_SHA:
        raise ValueError("Archive SHA-256 differs from the pinned UCI 350 release.")


def load_archive(path: Path) -> bytes:
    if path.exists():
        contents = path.read_bytes()
        verify_archive(contents)
        return contents
    with urlopen(URL, timeout=60) as response:
        contents = response.read()
    verify_archive(contents)
    atomic_write(path, contents)
    return contents


def profile(rows: Iterable[Mapping[str, object]]) -> dict:
    missing = Counter(dict.fromkeys(COLUMNS, 0))
    ids: set[int] = set()
    targets: Counter[int] = Counter()
    categories = {name: Counter() for name in DOCUMENTED}
    undocumented_status = 0
    nonpositive_limits = 0
    negative_bills = 0
    n = 0
    for n, row in enumerate(rows, start=1):
        values: dict[str, int] = {}
        for name in COLUMNS:
            value = row[name]
            if value in (None, ""):
                missing[name] += 1
                continue
            if not isinstance(value, (int, float)) or not float(value).is_integer():
                raise ValueError(f"Data row {n}, {name}: expected an integer.")
            values[name] = int(value)
        if "ID" not in values or values["ID"] in ids:
            raise ValueError(f"Data row {n}: missing or duplicate customer ID.")
        ids.add(values["ID"])
        if values.get(TARGET) not in (0, 1):
            raise ValueError(f"Data row {n}: target must be 0 or 1.")
        targets[values[TARGET]] += 1
        for name, counts in categories.items():
            if name in values:
                counts[values[name]] += 1
        undocumented_status += any(
            name in values and values[name] not in DOCUMENTED[name] for name in STATUS_MONTH
        )
        if "LIMIT_BAL" in values and values["LIMIT_BAL"] <= 0:
            nonpositive_limits += 1
        negative_bills += any(values.get(name, 0) < 0 for name in BILLS)
    if n == 0:
        raise ValueError("Workbook contains no customer rows.")
    return {
        "records": n,
        "unique_customer_ids": len(ids),
        "target_counts": {str(k): targets[k] for k in (0, 1)},
        "observed_event_fraction": targets[1] / n,
        "missing_by_column": dict(missing),
        "source_undocumented_codes": {
            name: {str(code): counts[code] for code in sorted(counts.keys() - DOCUMENTED[name])}
            for name, counts in categories.items()
        },
        "repayment_status_counts": {name: dict(categories[name]) for name in STATUS_MONTH},
        "months_by_repayment_field": STATUS_MONTH,
        "customers_with_any_undocumented_repayment_status": undocumented_status,
        "customers_with_nonpositive_limit": nonpositive_limits,
        "customers_with_any_negative_statement": negative_bills,
    }


def read_workbook(archive: Path) -> bytes:
    raw = load_archive(archive)
    with ZipFile(BytesIO(raw)) as z:
        return z.read(WORKBOOK)


def workbook_rows(workbook: bytes) -> Iterable[dict]:
    with xlrd.open_workbook(file_contents=workbook, on_demand=True) as book:
        sheet = book.sheet_by_name("Data")
        if sheet.row_values(1) != COLUMNS:
            raise ValueError("UCI workbook column names or order changed.")
        for i in range(2, sheet.nrows):
            yield dict(zip(COLUMNS, sheet.row_values(i), strict=True))


def run_audit(archive: Path, output: Path) -> dict:
    workbook = read_workbook(archive)
    report = profile(workbook_rows(workbook))
    report.update({
        "source_url": URL, "archive_sha256": ARCHIVE_SHA,
        "workbook_sha256": hashlib.sha256(workbook).hexdigest(),
    })
    atomic_write(output, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("data/raw/uci-350.zip"))
    parser.add_argument("--output", type=Path, default=Path("reports/uci350-audit.json"))
    args = parser.parse_args()
    if args.archive.resolve() == args.output.resolve():
        parser.error("Choose different paths for the archive and the audit report.")
    try:
        report = run_audit(args.archive, args.output)
    except (OSError, ValueError, URLError) as exc:
        parser.exit(1, f"UCI audit failed: {exc}\n")
    print(f"{report['records']:,} customers, {report['observed_event_fraction']:.2%} positive. Report: {args.output}")


if __name__ == "__main__":
    main()
