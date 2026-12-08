"""Freeze customer assignments for the single UCI 350 outcome cohort."""

import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path

import yaml

from .audit import (
    ARCHIVE_SHA, BILLS, PAYMENTS, STATUS_MONTH, TARGET,
    atomic_write, read_workbook, workbook_rows,
)

SEED = 42
FEATURES = ("LIMIT_BAL", *STATUS_MONTH, *BILLS, *PAYMENTS)
PARTITIONS = ("train", "validation", "test")
REGISTRY = Path("config/datasets.yaml")


def load_config() -> dict:
    """Read the cohort registry that maps dataset names to their sources."""
    with REGISTRY.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def assign(rows: Iterable[Mapping[str, object]], seed: int = SEED) -> dict[int, tuple[str, int]]:
    """Order each label group by a seeded hash of ID, independent of row order."""
    groups: dict[int, list[int]] = {0: [], 1: []}
    seen: set[int] = set()
    for row in rows:
        key, event = row["ID"], row[TARGET]
        if type(key) not in (int, float) or not float(key).is_integer() or key <= 0:
            raise ValueError("Expected a positive integer customer ID")
        customer = int(key)
        if customer in seen:
            raise ValueError("Duplicate customer ID")
        if type(event) not in (int, float) or event not in (0, 1):
            raise ValueError("Expected a binary outcome")
        seen.add(customer)
        groups[int(event)].append(customer)

    def order(customer: int) -> tuple[bytes, int]:
        return hashlib.sha256(f"{seed}:{customer}".encode("ascii")).digest(), customer

    assigned = {}
    for event, customers in groups.items():
        customers.sort(key=order)
        n = len(customers)
        holdout = (n + 2) // 5  # nearest integer to 20% of each label group
        if holdout == 0 or n <= 2 * holdout:
            raise ValueError("Each outcome must be represented in all three partitions")
        slices = (customers[:n-2*holdout], customers[n-2*holdout:n-holdout], customers[n-holdout:])
        for name, members in zip(PARTITIONS, slices, strict=True):
            for customer in members:
                assigned[customer] = (name, event)
    return assigned


def main(data_path: Path) -> None:
    workbook = read_workbook(data_path)
    assignments = assign(workbook_rows(workbook))
    manifest = ["customer_id,partition\n"]
    counts = {name: Counter() for name in PARTITIONS}
    for customer, (name, event) in sorted(assignments.items()):
        manifest.append(f"{customer},{name}\n")
        counts[name][event] += 1
    contents = "".join(manifest).encode("ascii")
    report = {
        "source_archive_sha256": ARCHIVE_SHA,
        "manifest_sha256": hashlib.sha256(contents).hexdigest(),
        "method": "stratified-sha256-id-v1", "seed": SEED,
        "candidate_inputs_at_september_close": FEATURES,
        "partitions": {
            name: {"customers": c.total(), "events": c[1], "event_fraction": c[1] / c.total()}
            for name, c in counts.items()
        },
    }
    atomic_write(Path("data/processed/customer-splits.csv"), contents)
    atomic_write(Path("reports/uci350-split.json"), (json.dumps(report, indent=2) + "\n").encode())
    for name, values in report["partitions"].items():
        print(f"{name}: {values['customers']:,} customers, {values['events']:,} events")


if __name__ == "__main__":
    registry = load_config()
    main(Path(registry["uci350"]["path"]))
