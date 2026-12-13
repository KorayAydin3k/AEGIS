"""Transfer the frozen Exeter 2024-1 calibration to Exeter 2024-2."""
import argparse
import json
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from scipy.special import expit
from threadpoolctl import threadpool_limits

import auto_recalibration as original
from auto_panel import ROOT, cohort, digest

PLAN = ROOT / "benchmarks/auto_frozen_plan.json"
SOURCES = ROOT / "benchmarks/auto_frozen_sources.json"
REPORT = ROOT / "reports/auto-frozen.json"
LOCK = "9b4a68c02ea77531b01c72c0d8b2a5be9b36e0b0885cb0539eab62fe475fb4a1"


def protocol():
    if digest(PLAN) != LOCK:
        raise ValueError("Frozen plan changed")
    plan = json.loads(PLAN.read_bytes())
    for name, expected in plan["sha256"].items():
        if digest(ROOT / name) != expected:
            raise ValueError("Frozen dependency changed: " + name)
    source = json.loads(original.REPORT.read_bytes())
    if source["calibration"] != plan["calibration"] or source["pool"] == plan["pool"]:
        raise ValueError("Wrong calibration source")
    return plan


def validate(files, plan):
    if [f["month"] for f in files] != plan["anchors"] + plan["outcomes"][1:]:
        raise ValueError("Unexpected filing sequence")
    c = plan["calibration"]
    cutoff = max(c["labels_by"], c["training_by"])
    for i, f in enumerate(files):
        end = date.fromisoformat(f["end"])
        filed = date.fromisoformat(f["filed"])
        if (end.isoformat()[:7] != f["month"] or (end + timedelta(days=1)).day != 1
                or filed <= end or f["filed"] <= cutoff
                or (i < 3 and f["filed"] >= plan["outcomes"][i] + "-01")):
            raise ValueError("Invalid chronology")
        prefix = "https://www.sec.gov/Archives/edgar/data/2013062/" + f["accession"].replace("-", "")
        if any(f[k] != prefix + "/eart2024-2_exhibit10" + n for k, n in
               (("url", "2.xml"), ("notes_url", "3.xml"))):
            raise ValueError("Wrong trust or exhibit")


@threadpool_limits.wrap(limits=1)
def build(training, data, download):
    plan = protocol()
    c = plan["calibration"]
    files = json.loads(SOURCES.read_bytes())
    validate(files, plan)
    ex = original.ex
    lr = ex.replay_models(training, download, json.loads(ex.prior.REPORT.read_bytes()))["logistic"]
    months = list(original.load(data, files, download))
    rows = []
    for i, month in enumerate(plan["outcomes"]):
        x, y, _, audit = cohort(*months[i:i+3])
        adjusted = expit(c["intercept"] + c["slope"] * lr.decision_function(x))
        metrics = original.compare(y, lr.predict_proba(x)[:, 1], adjusted, 4300 + i)
        rows.append(dict(anchor=files[i]["month"], scored_after=files[i]["filed"],
                         outcome=month, labels_filed=files[i+2]["filed"], **audit, **metrics))
    return dict(research_id="auto-frozen", pool=plan["pool"], plan_sha256=LOCK,
                manifest_sha256=digest(SOURCES), calibration_sha256=digest(original.REPORT),
                calibration=c, draws=original.DRAWS, evaluations=rows,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=ROOT / "data/raw/auto-transfer/2006743")
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-frozen/2013062")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.training, args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        if result.keys() != expected.keys() or any(result[k] != expected[k] for k in result if k != "runtime"):
            raise SystemExit("Frozen calibration replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
