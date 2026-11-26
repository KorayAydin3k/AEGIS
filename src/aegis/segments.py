"""Compare frozen validation scores with a one-field repayment benchmark."""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from .audit import atomic_write
from .baseline import capacity_capture, load_development, summarize
from .comparison import DRAWS, SEED, paired_loss
from .holdout import POLICY_SHA256, read_policy
from .split import FEATURES
from .xgb_calibration import load_selected_raw


def status_scores(train: np.ndarray, labels: np.ndarray, current: np.ndarray) -> np.ndarray:
    """Learn category rates with one prior observation at the training event rate."""
    prior = labels.mean()
    scores = np.full(len(current), prior)
    for code in np.unique(train):
        group = labels[train == code]
        scores[current == code] = (group.sum() + prior) / (len(group) + 1)
    return scores


def segment_summary(labels: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    flagged = scores >= threshold
    events = int(labels.sum())
    captured = int(labels[flagged].sum())
    interval = binomtest(captured, events).proportion_ci(method="wilson") if events else None
    return {
        "accounts": len(labels), "events": events, "flagged": int(flagged.sum()),
        "captured": captured, "missed": events - captured,
        "capture": captured / events if events else None,
        "capture_interval_95": [interval.low, interval.high] if interval else None,
        "mean_prediction": float(scores.mean()) if len(scores) else None,
        "observed_rate": float(labels.mean()) if len(labels) else None,
    }


def capture_difference(labels: np.ndarray, reference: np.ndarray, candidate: np.ndarray,
                      slots: int | None = None) -> dict:
    """Rebuild both equal-size queues on each paired, outcome-stratified resample."""
    classes = [np.flatnonzero(labels == value) for value in (0, 1)]
    rng = np.random.default_rng(SEED)
    differences = np.empty(DRAWS)
    for i in range(DRAWS):
        idx = np.concatenate([rng.choice(group, len(group), replace=True) for group in classes])
        differences[i] = capacity_capture(labels[idx], candidate[idx], slots) - capacity_capture(labels[idx], reference[idx], slots)
    lo, hi = np.quantile(differences, [0.025, 0.975])
    return {"delta": capacity_capture(labels, candidate, slots) - capacity_capture(labels, reference, slots),
            "lower_95": float(lo), "upper_95": float(hi)}


def validation_scores() -> tuple[dict, dict, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    contract, groups = load_development()
    pipeline, _ = load_selected_raw(contract)
    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    booster = pipeline.named_steps["tree"].get_booster().save_raw()
    if hashlib.sha256(booster).hexdigest() != policy["booster_sha256"] or contract["manifest_sha256"] != policy["manifest_sha256"]:
        raise ValueError("Validation models or customer assignments differ from the frozen policy")
    x_train, y_train = groups["train"]
    x, y = groups["validation"]
    field = FEATURES.index("PAY_0")
    benchmark = status_scores(x_train[:, field], y_train, x[:, field])
    scores = pipeline.predict_proba(x)[:, 1].astype(float)
    return contract, policy, x[:, field], y, benchmark, scores, len(y_train)


def main() -> None:
    contract, policy, status, y, benchmark, scores, training_customers = validation_scores()
    threshold = policy["cutoffs_low_to_high"][-1]
    groups_by_status = {"code_below_2": status < 2, "code_2_or_above": status >= 2}
    segments = {key: segment_summary(y[mask], scores[mask], threshold)
                for key, mask in groups_by_status.items()}
    if (sum(s["flagged"] for s in segments.values()) != policy["results"]["reviewed"]
            or sum(s["captured"] for s in segments.values()) != policy["results"]["true_positive"]):
        raise ValueError("Validation queues differ from the published operating point")
    report = {
        "partition": "validation", "outcome_month": "2005-10", "customers": len(y),
        "training_customers": training_customers, "policy_sha256": POLICY_SHA256,
        "manifest_sha256": contract["manifest_sha256"], "booster_sha256": policy["booster_sha256"],
        "threshold": threshold, "segments": segments,
        "models": {"status_only": summarize(y, benchmark), "xgboost": summarize(y, scores)},
        "paired_log_loss": paired_loss(y, benchmark, scores),
        "paired_capacity_capture": capture_difference(y, benchmark, scores),
    }
    atomic_write(Path("reports/uci350-segments.json"), (json.dumps(report, indent=2) + "\n").encode())
    print(f"Validation: {len(y):,} accounts, paired log loss change {report['paired_log_loss']['mean_delta']:+.5f}")


if __name__ == "__main__":
    main()
