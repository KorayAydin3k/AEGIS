"""Post-hoc decomposition of fixed monthly queues. No model selection."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

import auto_external as external
from auto_panel import ROOT, digest

REPORT = ROOT / "reports/auto-shift.json"
BANDS = ["0", "1–29", "30–59", "60–89", "90–119", "120+", "Missing"]


def weights(scores):
    slots = math.ceil(len(scores) / 10)
    cutoff = np.partition(scores, -slots)[-slots]
    w = (scores > cutoff).astype(float)
    tied = scores == cutoff
    w[tied] = (slots - w.sum()) / tied.sum()
    return w


def profile(x, y, models):
    bands = np.where(x[:, 1] == 1, 6, np.digitize(x[:, 0], [1, 30, 60, 90, 120]))
    queues = [weights(m.predict_proba(x)[:, 1]) for m in models] if models else []
    rows = []
    for i, label in enumerate(BANDS):
        mask = bands == i
        row = dict(band=label, n=int(mask.sum()), events=int(y[mask].sum()))
        for key, w in zip(("logistic", "boosting"), queues):
            row[key] = dict(slots=round(float(w[mask].sum()), 6),
                            caught=round(float(w[mask] @ y[mask]), 6))
        rows.append(row)
    return dict(n=len(y), median_balance=round(float(np.median(np.expm1(x[:, 2]))), 2), bands=rows)


def build(training, data, download):
    result = dict(research_id="auto-shift", external_sha256=digest(external.REPORT),
                  reference_sha256=digest(external.base.REPORT), months={})

    def observe(group, month, x, y, models):
        if group == "training":
            result["training"] = profile(x, y, None)
        else:
            result["months"].setdefault(month, {})[group] = profile(x, y, models)

    rebuilt = external.run(training, data, download, observe)
    published = json.loads(external.REPORT.read_bytes())
    for record in (rebuilt, published):
        record.pop("runtime")
    if rebuilt != published:
        raise ValueError("External replay mismatch")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=ROOT / "data/raw/auto-transfer/2006743")
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-external/2004812")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = build(args.training, args.data, args.download)
    if args.check and report != json.loads(REPORT.read_bytes()):
        raise SystemExit("Shift replay mismatch")
    print(json.dumps(report, indent=2, allow_nan=False))
