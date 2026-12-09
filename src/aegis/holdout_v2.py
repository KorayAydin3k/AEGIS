"""Retrain the raw XGBoost model on all development data and evaluate once on the held-out test cohort.

Trains on train + validation (24,000 customers) instead of train only (18,000), then scores the
frozen test cohort exactly once. The v1 review threshold is carried forward unchanged so the
review policy is identical between versions and no test data influences the threshold.

Nothing here modifies the v1 release: artifacts/selected-xgboost-v1.joblib and
reports/uci350-holdout.json are left untouched. The v2 model is a separate candidate
(evaluation only; promotion to a release requires a separate governance decision).
"""
import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import roc_auc_score

from .audit import atomic_write
from .baseline import load_groups, summarize
from .calibration import reliability
from .operating_point import evaluate_bands
from .xgb_calibration import FEATURES

# Frozen v1 review policy, carried forward unchanged.
POLICY_SHA256 = "fad514ed4f0e193fcd8feed2f9c15ee2442b071f7ef8517a3cad26258d2a9b8e"
V1_THRESHOLD = 0.5697740316390991
DRAWS = 2000
SEED = 42
MODEL_ID = "uci350-xgb-raw-v2"

# Identical frozen hyperparameters to the v1 raw XGBoost challenger.
XGB_PARAMS = {
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "tree_method": "hist",
    "learning_rate": 0.05,
    "min_child_weight": 5,
    "reg_lambda": 1.0,
    "max_depth": 3,
    "n_estimators": 220,
    "random_state": SEED,
    "n_jobs": 1,
    "device": "cpu",
}

ARTIFACT_PATH = Path("artifacts/selected-xgboost-v2.joblib")
REPORT_PATH = Path("reports/uci350-holdout-v2.json")


def training_frame() -> tuple[np.ndarray, np.ndarray]:
    """Concatenate train and validation into one development frame (24,000 customers)."""
    contract, groups = load_groups(("train", "validation", "test"))
    x_train, y_train = groups["train"]
    x_val, y_val = groups["validation"]
    x_dev = np.vstack([x_train, x_val])
    y_dev = np.concatenate([y_train, y_val])
    return x_dev, y_dev, contract, groups


def booster_hash(model) -> str:
    return hashlib.sha256(model.named_steps["tree"].get_booster().save_raw()).hexdigest()


def sampling_intervals(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    """Customer bootstrap within each observed outcome class, fixed pipeline and cutoffs."""
    rng = np.random.default_rng(SEED)
    negative, positive = (p[y == value] for value in (0, 1))
    labels = np.repeat([0, 1], [len(negative), len(positive)])
    samples = np.empty((DRAWS, 3))
    for i in range(DRAWS):
        good = rng.choice(negative, len(negative), replace=True)
        bad = rng.choice(positive, len(positive), replace=True)
        scores = np.concatenate((good, bad))
        samples[i] = (roc_auc_score(labels, scores), np.mean((scores - labels) ** 2),
                      np.mean(bad >= threshold))
    bounds = np.quantile(samples, [0.025, 0.975], axis=0).T
    return {name: {"lower": float(low), "upper": float(high)}
            for name, (low, high) in zip(("roc_auc", "brier_score", "recall"), bounds, strict=True)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Recompute and compare against the committed v2 report without writing")
    args = parser.parse_args()
    x_dev, y_dev, contract, groups = training_frame()
    x_test, y_test = groups["test"]

    counts = contract["partitions"]
    if len(y_test) != counts["test"]["customers"] or int(y_test.sum()) != counts["test"]["events"]:
        raise ValueError("Held-out cohort differs from the audited split")

    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    from xgboost import XGBClassifier

    from .audit import STATUS_MONTH

    categorical = [i for i, name in enumerate(FEATURES) if name in STATUS_MONTH]
    numeric = [i for i, name in enumerate(FEATURES) if name not in STATUS_MONTH]
    transform = ColumnTransformer([
        ("status", OneHotEncoder(handle_unknown="ignore"), categorical),
        ("amounts", StandardScaler(), numeric),
    ])
    pipeline = Pipeline([
        ("features", transform.set_params(sparse_threshold=0.0)),
        ("tree", XGBClassifier(**XGB_PARAMS)),
    ])
    pipeline.fit(x_dev, y_dev)

    scores = pipeline.predict_proba(x_test)[:, 1].astype(float)
    bhash = booster_hash(pipeline)

    policy_cutoffs = json.loads(Path("reports/uci350-operating-point.json").read_text())["cutoffs_low_to_high"]
    review = evaluate_bands(y_test, scores, np.asarray(policy_cutoffs))
    metrics = summarize(y_test, scores, include_capacity=False)

    validation_report = {
        "model_id": MODEL_ID,
        "source_archive_sha256": contract["source_archive_sha256"],
        "manifest_sha256": contract["manifest_sha256"],
        "feature_order": list(FEATURES),
        "xgboost_version": __import__("xgboost").__version__,
        "sklearn_version": __import__("sklearn").__version__,
        "chosen_parameters": XGB_PARAMS,
        "training_customers": int(len(y_dev)),
        "evaluation_customers": int(len(y_test)),
        "evaluation_events": int(y_test.sum()),
        "rule": "review if raw event probability >= frozen v1 threshold; include all ties",
        "threshold": V1_THRESHOLD,
        "note": "v1 review threshold carried forward unchanged; test data used for evaluation only.",
    }
    buffer = BytesIO()
    joblib.dump({"pipeline": pipeline, "validation_report": validation_report}, buffer)
    artifact_bytes = buffer.getvalue()

    report = {
        "partition": "test", "cohort": "October 2005", "model": MODEL_ID,
        "customers": int(len(y_test)), "events": int(y_test.sum()),
        "policy_sha256": POLICY_SHA256,
        "source_archive_sha256": contract["source_archive_sha256"],
        "manifest_sha256": contract["manifest_sha256"],
        "booster_sha256": bhash, "feature_order": list(FEATURES),
        "metrics": metrics,
        "calibration": reliability(y_test, scores),
        "frozen_validation_cutoffs": policy_cutoffs,
        "review": review,
        "bootstrap": {"method": "customer percentile intervals stratified by outcome",
                      "seed": SEED, "draws": DRAWS, "coverage": 0.95,
                      "intervals": sampling_intervals(y_test, scores, V1_THRESHOLD)},
    }
    contents = (json.dumps(report, indent=2) + "\n").encode()
    if args.check:
        published = REPORT_PATH.read_bytes()
        if hashlib.sha256(published).hexdigest() != hashlib.sha256(contents).hexdigest():
            raise ValueError("Recomputed v2 holdout report differs from the committed evaluation")
        artifact = joblib.load(ARTIFACT_PATH)
        if artifact["validation_report"]["model_id"] != MODEL_ID:
            raise ValueError("Committed v2 artifact model id differs")
        print(f"Verified committed v2 holdout report (model {MODEL_ID}).")
    else:
        atomic_write(ARTIFACT_PATH, artifact_bytes)
        atomic_write(REPORT_PATH, contents)
    print(f"Model {MODEL_ID}: trained on {len(y_dev):,} development customers; "
          f"evaluated on {len(y_test):,} held-out customers.")
    print(f"ROC-AUC {metrics['roc_auc']:.6f}; log loss {metrics['log_loss']:.6f}; "
          f"Brier {metrics['brier_score']:.6f}; AP {metrics['average_precision']:.6f}")
    print(f"Frozen v1 threshold {V1_THRESHOLD:.8f}; reviewed {review['reviewed']}; "
          f"captured {review['true_positive']}/{int(y_test.sum())} events "
          f"(recall {review['recall']:.4f})")


if __name__ == "__main__":
    main()
