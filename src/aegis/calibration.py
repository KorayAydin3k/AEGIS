"""Assess unadjusted and sigmoid-adjusted probabilities on frozen validation customers."""
import json
import warnings
from io import BytesIO
from pathlib import Path

import numpy as np
from matplotlib.figure import Figure
from sklearn.calibration import CalibratedClassifierCV
from sklearn.exceptions import ConvergenceWarning
from sklearn.model_selection import StratifiedKFold

from .audit import atomic_write
from .baseline import load_development, model_pipeline, summarize


def reliability(y: np.ndarray, p: np.ndarray) -> dict:
    """Ten fixed-width bins. An exact boundary enters the higher bin, except 1."""
    if p.ndim != 1 or y.shape != p.shape or not len(p):
        raise ValueError("Expected matching, nonempty one-dimensional arrays.")
    if not np.isin(y, [0, 1]).all() or not (np.isfinite(p) & (p >= 0) & (p <= 1)).all():
        raise ValueError("Expected binary labels and finite probabilities in [0, 1].")
    edges = np.arange(11) / 10
    indexes = np.searchsorted(edges[1:-1], p, side="right")
    bands = []
    total_error = 0.0
    for i in range(10):
        mask = indexes == i
        n = int(mask.sum())
        events = int(y[mask].sum())
        predicted = float(p[mask].mean()) if n else None
        observed = events / n if n else None
        if n:
            total_error += n * abs(observed - predicted)
        bands.append(dict(lower=edges[i], upper=edges[i+1], customers=n, events=events,
                          mean_prediction=predicted, observed_fraction=observed))
    return {"ece_10_fixed_bins": total_error / len(p), "bands": bands}


def reliability_chart(models: dict) -> bytes:
    fig = Figure(figsize=(6.8, 5.2), layout="constrained")
    ax = fig.subplots()
    ax.plot([0, 1], [0, 1], "--", color="0.65", label="Perfect calibration")
    for name, color, marker in [("raw", "#175c77", "o"), ("sigmoid", "#ac641f", "s")]:
        bands = [b for b in models[name]["bands"] if b["customers"]]
        ax.plot([b["mean_prediction"] for b in bands], [b["observed_fraction"] for b in bands],
                marker=marker, color=color, label=name.capitalize())
    ax.set(xlim=(0, 1), ylim=(0, 1.03), xlabel="Mean predicted probability",
           ylabel="Observed event fraction", title="One-month payment risk · validation cohort")
    ax.legend()
    output = BytesIO()
    fig.savefig(output, format="png", dpi=140)
    return output.getvalue()


def main() -> None:
    contract, groups = load_development()
    x, y = groups["train"]
    x_val, y_val = groups["validation"]
    folds = StratifiedKFold(5, shuffle=True, random_state=42)
    model = CalibratedClassifierCV(model_pipeline(), method="sigmoid", cv=folds, ensemble=False)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(x, y)
    # ensemble=False refits one base estimator on all training rows. Compare the
    # same fitted coefficients before and after the out-of-fold sigmoid mapping.
    raw = model.calibrated_classifiers_[0].estimator.predict_proba(x_val)[:, 1]
    adjusted = model.predict_proba(x_val)[:, 1]
    results = {}
    for name, scores in (("raw", raw), ("sigmoid", adjusted)):
        results[name] = {**summarize(y_val, scores), **reliability(y_val, scores)}
    report = dict(manifest_sha256=contract["manifest_sha256"], source_archive_sha256=contract["source_archive_sha256"],
                  fit_customers=len(y), validation_customers=len(y_val), folds=5, seed=42, models=results)
    atomic_write(Path("reports/uci350-calibration.png"), reliability_chart(results))
    atomic_write(Path("reports/uci350-calibration.json"), (json.dumps(report, indent=2) + "\n").encode())
    for name, result in results.items():
        print(f"{name}: Brier {result['brier_score']:.6f}, log loss {result['log_loss']:.6f}, "
              f"ECE {result['ece_10_fixed_bins']:.6f}")


if __name__ == "__main__":
    main()
