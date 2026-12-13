"""Exploratory monotone challenger on previously inspected auto cohorts."""
import argparse
import json
from pathlib import Path

from sklearn.ensemble import HistGradientBoostingClassifier

import auto_external as external
from auto_panel import ROOT, digest, evaluate
from auto_shift import weights
from auto_transfer import TREE, DRAWS, paired_interval

REPORT = ROOT / "reports/auto-monotone.json"
CONFIG = dict(**TREE, monotonic_cst=[1, 0, 0])


def fit(x, y):
    return HistGradientBoostingClassifier(**CONFIG).fit(x, y)


def build(training, data, download):
    rows = []
    candidate = None

    def observe(group, month, x, y, models):
        nonlocal candidate
        if group == "training":
            if candidate is not None:
                raise ValueError("Unexpected refit")
            candidate = fit(x, y)
            return
        scores = candidate.predict_proba(x)[:, 1]
        result = evaluate(y, scores)
        row = dict(group=group, outcome=month, labeled=len(y), events=int(y.sum()), monotone=result)
        band = (x[:, 1] == 0) & (x[:, 0] >= 60) & (x[:, 0] < 90)
        row["band_events"] = int(y[band].sum())
        row["band_caught"] = {"monotone": round(float(weights(scores)[band] @ y[band]), 4)}
        for name, model in zip(("logistic", "boosting"), models):
            original = model.predict_proba(x)[:, 1]
            row[name] = evaluate(y, original)
            row["band_caught"][name] = round(float(weights(original)[band] @ y[band]), 4)
            row["vs_" + name] = dict(
                delta=round(result["expected_caught"] - row[name]["expected_caught"], 4),
                interval=paired_interval(y, original, scores, 3900 + len(rows)))
        rows.append(row)

    rebuilt = external.run(training, data, download, observe)
    published = json.loads(external.REPORT.read_bytes())
    runtime = rebuilt.pop("runtime")
    published.pop("runtime")
    if rebuilt != published:
        raise ValueError("Baseline replay mismatch")
    return dict(research_id="auto-monotone", external_sha256=digest(external.REPORT),
                reference_sha256=digest(external.base.REPORT), features=published["features"],
                training=published["training"], config=CONFIG, draws=DRAWS,
                evaluations=rows, runtime=runtime)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=ROOT / "data/raw/auto-transfer/2006743")
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-external/2004812")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.training, args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        if result.keys() != expected.keys() or any(result[k] != expected[k] for k in result if k != "runtime"):
            raise SystemExit("Monotone replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
