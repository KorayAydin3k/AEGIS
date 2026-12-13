"""Transport the Bridgecrest specification to Santander Drive 2024-1."""
import argparse
import json
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from threadpoolctl import threadpool_limits

import auto_transfer as base
from auto_panel import ROOT, cohort, digest, evaluate, obtain, read_month

MANIFEST = ROOT / "benchmarks/auto_external_sources.json"
REPORT = ROOT / "reports/auto-external.json"
POOL = "Santander Drive 2024-1"


def validate(files, cutoff):
    if [f["month"] for f in files] != [f"2026-{i:02}" for i in range(6, 11)]:
        raise ValueError("Unexpected external months")
    for f in files:
        end = date.fromisoformat(f["end"])
        filing = date.fromisoformat(f["filed"])
        if (end.isoformat()[:7] != f["month"] or filing.replace(day=1) != end + timedelta(days=1)
                or f["filed"] <= cutoff):
            raise ValueError("Invalid filing chronology")
        prefix = ("https://www.sec.gov/Archives/edgar/data/2004812/"
                  + f["accession"].replace("-", "") + "/sdart241ex10")
        if f["url"] != prefix + "2.xml" or f["notes_url"] != prefix + "3.xml":
            raise ValueError("Wrong trust or exhibit")


def sample(months, i, include_omitted=False):
    target = months[i+2]
    if include_omitted:
        # Only an existing row can count as having no positive disclosure.
        target = {k: (b, d, 0 if c is None else c) for k, (b, d, c) in target.items()}
    return cohort(months[i], months[i+1], target)


def fit_reference(folder, download, observe=None):
    prior = json.loads(base.REPORT.read_bytes())
    files = json.loads(base.MANIFEST.read_bytes())["2024-1"]
    base.validate_calendar("2024-1", files)
    if (prior["manifest_sha256"] != digest(base.MANIFEST) or prior["boosting"] != base.TREE
            or prior["training"]["labels_filed_by"] != files[4]["filed"]):
        raise ValueError("Reference inputs changed")
    months = {i: read_month(obtain(folder, f, download), date.fromisoformat(f["end"]))
              for i, f in enumerate(files, 1)}
    training = [sample(months, i) for i in (1, 2, 3)]
    if [r[3] for r in training] != prior["training"]["cohorts"]:
        raise ValueError("Training sample changed")
    x = np.vstack([r[0] for r in training])
    y = np.concatenate([r[1] for r in training])
    models = (base.make_pipeline(base.StandardScaler(), base.LogisticRegression(C=1.0, max_iter=1000)).fit(x, y),
              base.HistGradientBoostingClassifier(**base.TREE).fit(x, y))
    if observe:
        observe("training", None, x, y, models)
    for i in (6, 7, 8):
        x, y, _, audit = sample(months, i)
        ref = next(r for r in prior["evaluations"] if r["pool"] == "2024-1" and r["anchor"] == files[i-1]["month"])
        for name, model in zip(("logistic", "boosting"), models):
            if evaluate(y, model.predict_proba(x)[:, 1]) != ref[name] or any(ref[k] != v for k, v in audit.items()):
                raise ValueError("Reference evaluation changed")
        if observe:
            observe("reference", ref["outcome"], x, y, models)
    return prior, models


def compare(data, models, seed):
    x, y, _, audit = data
    left, right = [m.predict_proba(x)[:, 1] for m in models]
    a, b = evaluate(y, left), evaluate(y, right)
    return dict(**audit, logistic=a, boosting=b,
                expected_caught_delta=round(b["expected_caught"] - a["expected_caught"], 4),
                interval=base.paired_interval(y, left, right, seed))


@threadpool_limits.wrap(limits=1)
def run(training, data, download, observe=None):
    prior, models = fit_reference(training, download, observe)
    files = json.loads(MANIFEST.read_bytes())
    validate(files, prior["training"]["labels_filed_by"])
    months = {}
    for i, f in enumerate(files, 6):
        notes = obtain(data, dict(month=f["month"] + "-notes", url=f["notes_url"],
                                  sha256=f["notes_sha256"]), download)
        if b"prior to the first reporting period in which a full or partial charge-off" not in notes.read_bytes():
            raise ValueError("Review the omission convention")
        months[i] = read_month(obtain(data, f, download), date.fromisoformat(f["end"]))
    rows = []
    for i in (6, 7, 8):
        anchor, _, outcome = files[i-6:i-3]
        primary = sample(months, i)
        expanded = sample(months, i, True)
        strict = compare(primary, models, 3700+i)
        sensitivity = compare(expanded, models, 3800+i)
        if observe:
            observe("strict", outcome["month"], *primary[:2], models)
            observe("sensitivity", outcome["month"], *expanded[:2], models)
        rows.append(dict(pool=POOL, anchor=anchor["month"], scored_after=anchor["filed"],
                         outcome=outcome["month"], labels_filed=outcome["filed"], **strict,
                         omitted=sensitivity["labeled"] - strict["labeled"], sensitivity=sensitivity))
    return dict(research_id="auto-external", manifest_sha256=digest(MANIFEST),
                reference_sha256=digest(base.REPORT), training=prior["training"],
                features=prior["features"], boosting=base.TREE, draws=base.DRAWS,
                rows_by_trust={POOL: [len(m) for m in months.values()]}, evaluations=rows,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=ROOT / "data/raw/auto-transfer/2006743")
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-external/2004812")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = run(args.training, args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        if result.keys() != expected.keys() or any(result[k] != expected[k] for k in result if k != "runtime"):
            raise SystemExit("External replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
