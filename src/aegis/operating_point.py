"""Freeze validation score bands and a capacity-based review threshold."""
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score, roc_curve

from .audit import atomic_write
from .baseline import load_development, summarize
from .xgb_calibration import load_selected_raw


def check_scores(scores: np.ndarray) -> None:
    if scores.ndim != 1 or not scores.size or not np.all(np.isfinite(scores) & (scores >= 0) & (scores <= 1)):
        raise ValueError("Expected a nonempty vector of probabilities in [0, 1]")


def validation_edges(scores: np.ndarray) -> np.ndarray:
    """Use observed cutoffs. Equality moves the customer to the higher band."""
    check_scores(scores)
    if len(scores) < 10:
        raise ValueError("Ten risk bands require at least ten validation scores")
    return np.sort(scores)[len(scores) * np.arange(1, 10) // 10]


def assign_bands(scores: np.ndarray, edges: np.ndarray) -> np.ndarray:
    """Return zero-based validation band indices, with equality in the higher band."""
    check_scores(scores)
    if edges.shape != (9,) or not np.all(np.diff(edges) >= 0):
        raise ValueError("Expected nine ordered validation cutoffs")
    check_scores(edges)
    return np.searchsorted(edges, scores, side="right")


def evaluate_bands(y: np.ndarray, scores: np.ndarray, edges: np.ndarray) -> dict:
    bands = assign_bands(scores, edges)
    if y.shape != scores.shape or not np.array_equal(np.unique(y), [0, 1]):
        raise ValueError("Expected matching labels containing both binary classes")
    rows = []
    for index in range(10):
        mask = bands == index
        count = int(mask.sum())
        events = int(y[mask].sum())
        rows.append({"band_low_to_high": index + 1, "customers": count, "events": events,
                     "observed_fraction": events / count if count else None,
                     "mean_prediction": float(scores[mask].mean()) if count else None})
    review = scores >= edges[-1]
    reviewed = int(review.sum())
    tp = int(y[review].sum())
    fn = int(y[~review].sum())
    fp, tn = reviewed - tp, len(y) - reviewed - fn
    fpr, tpr, _ = roc_curve(y, scores)
    return {
        "bands": rows, "gini": float(2 * roc_auc_score(y, scores) - 1),
        "ks": float(np.max(tpr - fpr)), "threshold": float(edges[-1]),
        "reviewed": reviewed, "review_fraction": reviewed / len(y),
        "at_threshold": int(np.count_nonzero(scores == edges[-1])),
        "true_positive": tp, "false_positive": fp, "true_negative": tn, "false_negative": fn,
        "precision": tp / reviewed if reviewed else None, "recall": tp / (tp + fn),
        "f1": 2 * tp / (2 * tp + fp + fn),
    }


def main() -> None:
    contract, groups = load_development()
    x, y = groups["validation"]
    model, selected = load_selected_raw(contract)
    scores = model.predict_proba(x)[:, 1].astype(float)
    metrics = summarize(y, scores)
    if any(value != selected["models"]["raw"][key] for key, value in metrics.items()):
        raise ValueError("Validation predictions differ from the model selection report")
    edges = validation_edges(scores)
    results = evaluate_bands(y, scores, edges)
    report = {
        "partition": "validation", "customers": len(y), "events": int(y.sum()),
        "manifest_sha256": contract["manifest_sha256"], "source_archive_sha256": contract["source_archive_sha256"],
        "booster_sha256": hashlib.sha256(model.named_steps["tree"].get_booster().save_raw()).hexdigest(),
        "feature_order": selected["feature_order"], "review_capacity_assumption": 0.10,
        "rule": "review if raw event probability >= highest frozen cutoff; include all ties",
        "cutoffs_low_to_high": edges.tolist(), "results": results,
    }
    atomic_write(Path("reports/uci350-operating-point.json"), (json.dumps(report, indent=2) + "\n").encode())
    print(f"Threshold {edges[-1]:.8f}; reviewed {results['reviewed']}/{len(y)}; "
          f"captured {results['true_positive']}/{int(y.sum())} events")


if __name__ == "__main__":
    main()
