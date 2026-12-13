"""Evaluate the frozen auto specifications on Exeter 2024-1."""
import argparse
import json
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from threadpoolctl import threadpool_limits

import auto_monotone as prior
from auto_holdout import evaluate_queue, replay_models
from auto_panel import ROOT, cohort, digest, obtain, read_month
from auto_transfer import DRAWS

PLAN = ROOT / "benchmarks/auto_exeter_plan.json"
SOURCES = ROOT / "benchmarks/auto_exeter_sources.json"
REPORT = ROOT / "reports/auto-exeter.json"
LOCK = "feec101b10c533bedbdfdbdec41db9a2e7ff08be6071ec2be0aacf2c281f4fdb"


def protocol():
    if digest(PLAN) != LOCK:
        raise ValueError("Exeter plan changed")
    plan = json.loads(PLAN.read_bytes())
    for name, expected in plan["sha256"].items():
        if digest(ROOT / name) != expected:
            raise ValueError("Frozen dependency changed: " + name)
    return plan


def validate(files, plan, cutoff):
    if [f["month"] for f in files] != plan["anchors"] + plan["outcomes"][1:]:
        raise ValueError("Unexpected months")
    for i, f in enumerate(files):
        end = date.fromisoformat(f["end"])
        filed = date.fromisoformat(f["filed"])
        if (end.isoformat()[:7] != f["month"] or (end + timedelta(days=1)).day != 1
                or filed <= end or f["filed"] <= cutoff
                or (i < 3 and f["filed"] >= plan["outcomes"][i] + "-01")):
            raise ValueError("Invalid chronology")
        prefix = "https://www.sec.gov/Archives/edgar/data/2005087/" + f["accession"].replace("-", "")
        if any(f[key] != prefix + "/eart2024-1_exhibit10" + suffix for key, suffix in
               (("url", "2.xml"), ("notes_url", "3.xml"))):
            raise ValueError("Wrong Exeter exhibit")


def zero_balance_target(target):
    return {key: (balance, days, charge if balance == 0 or charge is None or charge < 0 else 0)
            for key, (balance, days, charge) in target.items() if balance is not None and balance >= 0}


@threadpool_limits.wrap(limits=1)
def build(training, data, download):
    plan = protocol()
    published = json.loads(prior.REPORT.read_bytes())
    files = json.loads(SOURCES.read_bytes())
    validate(files, plan, published["training"]["labels_filed_by"])
    models = replay_models(training, download, published)
    months = []
    for f in files:
        notes = obtain(data, dict(month=f["month"] + "-notes", url=f["notes_url"],
                                  sha256=f["notes_sha256"]), download)
        if b"small balance write-downs" not in notes.read_bytes():
            raise ValueError("Review Exeter charge convention")
        months.append(read_month(obtain(data, f, download), date.fromisoformat(f["end"])))
    rows = []
    for i in range(3):
        anchor, interim, target = months[i:i+3]
        for group, labels in (("strict", target), ("sensitivity", zero_balance_target(target))):
            x, y, _, audit = cohort(anchor, interim, labels)
            rows.append(evaluate_queue(models, x, y, audit, group, files[i], files[i+2], 4100 + len(rows)))
    return dict(research_id="auto-exeter", pool=plan["pool"], plan_sha256=LOCK,
                manifest_sha256=digest(SOURCES), config=prior.CONFIG, training=published["training"],
                features=published["features"], evaluations=rows, draws=DRAWS,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=ROOT / "data/raw/auto-transfer/2006743")
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-exeter/2005087")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.training, args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        if result.keys() != expected.keys() or any(result[k] != expected[k] for k in result if k != "runtime"):
            raise SystemExit("Exeter replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
