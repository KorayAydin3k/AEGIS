"""Fixed trust holdout for the three Batch 39 auto specifications."""
import argparse
import json
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from threadpoolctl import threadpool_limits

import auto_external as external
import auto_monotone as prior
from auto_panel import ROOT, digest, evaluate, obtain, read_month
from auto_shift import weights
from auto_transfer import DRAWS, paired_interval

PLAN = ROOT / "benchmarks/auto_holdout_plan.json"
SOURCES = ROOT / "benchmarks/auto_holdout_sources.json"
REPORT = ROOT / "reports/auto-holdout.json"
LOCK = "e89c503699f41e5a5978722c36a9c1b3daffd8379087ab750682fd9f2a83d04d"


def protocol():
    if digest(PLAN) != LOCK:
        raise ValueError("Protocol changed")
    plan = json.loads(PLAN.read_bytes())
    for name, expected in plan["sha256"].items():
        if digest(ROOT / name) != expected:
            raise ValueError("Frozen dependency changed: " + name)
    return plan


def validate(files, plan, cutoff):
    if [f["month"] for f in files] != plan["anchors"] + plan["outcomes"][1:]:
        raise ValueError("Unexpected months")
    for f in files:
        end = date.fromisoformat(f["end"])
        filed = date.fromisoformat(f["filed"])
        if (end.isoformat()[:7] != f["month"] or end + timedelta(days=1) != filed.replace(day=1)
                or f["filed"] <= cutoff):
            raise ValueError("Invalid chronology")
        prefix = "https://www.sec.gov/Archives/edgar/data/2018245/" + f["accession"].replace("-", "")
        if any(f[key] != prefix + "/sdart242ex10" + suffix for key, suffix in
               (("url", "2.xml"), ("notes_url", "3.xml"))):
            raise ValueError("Wrong holdout exhibit")


def replay_models(training, download, published):
    models = {}

    def observe(group, month, x, y, baseline):
        if group == "training":
            models.update(logistic=baseline[0], boosting=baseline[1], monotone=prior.fit(x, y))
        else:
            ref = next(r for r in published["evaluations"] if r["group"] == "reference" and r["outcome"] == month)
            for k, model in models.items():
                if evaluate(y, model.predict_proba(x)[:, 1]) != ref[k]:
                    raise ValueError("Reference replay mismatch")

    external.fit_reference(training, download, observe)
    return models


def evaluate_queue(models, x, y, audit, group, anchor, outcome, seed):
    scores = {k: model.predict_proba(x)[:, 1] for k, model in models.items()}
    band = (x[:, 1] == 0) & (x[:, 0] >= 60) & (x[:, 0] < 90)
    row = dict(group=group, anchor=anchor["month"], scored_after=anchor["filed"],
               outcome=outcome["month"], labels_filed=outcome["filed"], **audit,
               band_events=int(y[band].sum()), band_caught={})
    for k, score in scores.items():
        row[k] = evaluate(y, score)
        row["band_caught"][k] = round(float(weights(score)[band] @ y[band]), 4)
    for k in ("logistic", "boosting"):
        row["vs_" + k] = dict(
            delta=round(row["monotone"]["expected_caught"] - row[k]["expected_caught"], 4),
            interval=paired_interval(y, scores[k], scores["monotone"], seed))
    return row


@threadpool_limits.wrap(limits=1)
def build(training, data, download):
    plan = protocol()
    published = json.loads(prior.REPORT.read_bytes())
    files = json.loads(SOURCES.read_bytes())
    validate(files, plan, published["training"]["labels_filed_by"])
    models = replay_models(training, download, published)
    months = {}
    for i, f in enumerate(files):
        notes = obtain(data, dict(month=f["month"] + "-notes", url=f["notes_url"],
                                  sha256=f["notes_sha256"]), download)
        if b"prior to the first reporting period in which a full or partial charge-off" not in notes.read_bytes():
            raise ValueError("Review omission convention")
        months[i] = read_month(obtain(data, f, download), date.fromisoformat(f["end"]))
    rows = []
    for i, month in enumerate(plan["outcomes"]):
        for group in ("strict", "sensitivity"):
            x, y, _, audit = external.sample(months, i, group == "sensitivity")
            row = evaluate_queue(models, x, y, audit, group, files[i], files[i+2], 4000 + len(rows))
            rows.append(row)
    return dict(research_id="auto-holdout", pool=plan["pool"], plan_sha256=LOCK,
                manifest_sha256=digest(SOURCES), config=prior.CONFIG, training=published["training"],
                features=published["features"], evaluations=rows, draws=DRAWS,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=ROOT / "data/raw/auto-transfer/2006743")
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-holdout/2018245")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.training, args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        if result.keys() != expected.keys() or any(result[k] != expected[k] for k in result if k != "runtime"):
            raise SystemExit("Holdout replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
