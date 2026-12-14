"""Rebuild the published auto studies and emit one complete replay inventory."""
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import subprocess
import sys

import numpy
import scipy
import sklearn

ROOT = Path(__file__).resolve().parents[1]
JOBS = ("panel", "transfer", "external", "shift", "monotone", "holdout",
        "exeter", "recalibration", "frozen", "transport", "sponsor", "confirmation")
INVENTORY = ROOT / "reports/recorded-auto-replays.json"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def report_id(job):
    return "bridgecrest-2024-1-pilot" if job == "panel" else "auto-" + job


def snapshot():
    files = [*ROOT.glob("benchmarks/auto_*.py"), *ROOT.glob("benchmarks/auto_*.json")]
    return {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in sorted(files)}


def compare(job, rebuilt):
    name = report_id(job)
    path = "reports/" + name + ".json"
    raw = (ROOT / path).read_bytes()
    if json.loads(raw)["research_id"] != name or rebuilt != raw:
        raise ValueError("Byte mismatch for " + name)
    return dict(report_path=path, report_sha256=sha(raw), rebuilt_sha256=sha(rebuilt),
                runner="benchmarks/auto_" + job + ".py", comparison="bytes")


def inventory(records, sources):
    if set(records) != {report_id(j) for j in JOBS} or sources != snapshot():
        raise ValueError("Incomplete inventory or changed source files")
    return dict(schema_version=1, runtime=dict(python=platform.python_version(),
                numpy=numpy.__version__, scipy=scipy.__version__, sklearn=sklearn.__version__),
                source_sha256=sources, records=records)


def rebuild(download):
    sources = snapshot()
    records = {}
    for job in JOBS:
        args = [sys.executable, f"benchmarks/auto_{job}.py", "--check"]
        if download:
            args.append("--download")
        print("Replaying", job, file=sys.stderr)
        raw = subprocess.check_output(args, cwd=ROOT, env=dict(os.environ, OMP_NUM_THREADS="2",
                                                               OPENBLAS_NUM_THREADS="1"))
        records[report_id(job)] = compare(job, raw)
    return inventory(records, sources)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = rebuild(args.download)
    if args.check:
        expected = json.loads(INVENTORY.read_bytes())
        if any(result[k] != expected[k] for k in ("records", "source_sha256")):
            raise SystemExit("Replay inventory mismatch")
    print(json.dumps(result, indent=2, sort_keys=True))
