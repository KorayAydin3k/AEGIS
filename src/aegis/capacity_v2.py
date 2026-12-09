"""Compare v1 and v2 raw XGBoost models at fixed review capacity on the frozen test cohort.

Both models use identical frozen hyperparameters; v2 trains on train + validation (24,000
customers) while v1 trains on train only (18,000). Review capacity is fixed at
5%, 10% and 20%, so only discrimination matters. Paired bootstrap intervals
quantify sampling uncertainty conditional on the fitted models and this cohort.

This is a candidate comparison only: v1 remains the released model.
"""
import hashlib
import json
from io import BytesIO
from pathlib import Path

import joblib
import numpy as np

from .audit import atomic_write
from .baseline import capacity_capture, load_groups
from .comparison import DRAWS, SEED
from .split import FEATURES

V1_ARTIFACT = Path("artifacts/selected-xgboost-v1.joblib")
V2_ARTIFACT = Path("artifacts/selected-xgboost-v2.joblib")
V1_MODEL_ID = "uci350-xgb-raw-v1"
V2_MODEL_ID = "uci350-xgb-raw-v2"
REPORT_PATH = Path("reports/uci350-capacity-v2.json")

CAPACITIES = (0.05, 0.10, 0.20)


def booster_hash(model) -> str:
    return hashlib.sha256(model.named_steps["tree"].get_booster().save_raw()).hexdigest()


def load_pipeline(artifact_path: Path):
    artifact = joblib.load(artifact_path)
    return artifact["pipeline"], artifact["validation_report"]


def queue_at_capacity(y: np.ndarray, scores: np.ndarray, capacity: float) -> dict:
    slots = max(1, int(len(y) * capacity))
    capture = capacity_capture(y, scores, slots)
    return {
        "capacity_percent": capacity * 100,
        "slots": slots,
        "event_capture": capture,
        "expected_events_reviewed": capture * int(y.sum()),
        "expected_events_outside": int(y.sum()) - int(round(capture * int(y.sum()))),
        "expected_queue_precision": capture * int(y.sum()) / slots if slots else None,
    }


def paired_capture_difference(y: np.ndarray, a: np.ndarray, b: np.ndarray, capacity: float,
                              draws: int = DRAWS) -> dict:
    """Rebuild both equal-size queues on each paired, outcome-stratified resample."""
    classes = [np.flatnonzero(y == value) for value in (0, 1)]
    rng = np.random.default_rng(SEED)
    differences = np.empty(draws)
    slots = max(1, int(len(y) * capacity))
    for i in range(draws):
        idx = np.concatenate([rng.choice(group, len(group), replace=True) for group in classes])
        differences[i] = capacity_capture(y[idx], a[idx], slots) - capacity_capture(y[idx], b[idx], slots)
    lo, hi = np.quantile(differences, [0.025, 0.975])
    return {"mean_delta": float(differences.mean()), "lower_95": float(lo), "upper_95": float(hi)}


def main() -> None:
    contract, _ = load_groups(("test",))
    v1_pipeline, v1_selected = load_pipeline(V1_ARTIFACT)
    v2_pipeline, v2_selected = load_pipeline(V2_ARTIFACT)

    _, test_groups = load_groups(("test",))
    x_test, y_test = test_groups["test"]

    counts = contract["partitions"]
    if len(y_test) != counts["test"]["customers"] or int(y_test.sum()) != counts["test"]["events"]:
        raise ValueError("Held-out cohort differs from the audited split")

    v1_scores = v1_pipeline.predict_proba(x_test)[:, 1].astype(float)
    v2_scores = v2_pipeline.predict_proba(x_test)[:, 1].astype(float)

    scenarios = []
    for capacity in CAPACITIES:
        scenarios.append({
            "capacity_percent": capacity * 100,
            "slots": max(1, int(len(y_test) * capacity)),
            "v1": queue_at_capacity(y_test, v1_scores, capacity),
            "v2": queue_at_capacity(y_test, v2_scores, capacity),
            "v2_minus_v1": paired_capture_difference(y_test, v2_scores, v1_scores, capacity),
        })

    report = {
        "partition": "test",
        "cohort": "October 2005",
        "customers": int(len(y_test)),
        "events": int(y_test.sum()),
        "manifest_sha256": contract["manifest_sha256"],
        "source_archive_sha256": contract["source_archive_sha256"],
        "v1_model_id": V1_MODEL_ID,
        "v1_booster_sha256": booster_hash(v1_pipeline),
        "v2_model_id": V2_MODEL_ID,
        "v2_booster_sha256": booster_hash(v2_pipeline),
        "bootstrap_draws": DRAWS,
        "seed": SEED,
        "tie_policy": "proportional credit among customers tied for the remaining slots",
        "scenarios": scenarios,
    }
    atomic_write(REPORT_PATH, (json.dumps(report, indent=2) + "\n").encode("utf-8"))
    for scenario in scenarios:
        cap = scenario["capacity_percent"]
        d = scenario["v2_minus_v1"]
        print(f"{cap:.0f}% capacity ({scenario['slots']} slots): "
              f"v1 capture {scenario['v1']['event_capture']:.4f}, "
              f"v2 capture {scenario['v2']['event_capture']:.4f}, "
              f"delta {d['mean_delta']:+.4f} [{d['lower_95']:+.4f}, {d['upper_95']:+.4f}]")


if __name__ == "__main__":
    main()
