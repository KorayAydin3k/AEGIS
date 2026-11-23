"""Training-only selection of an XGBoost challenger and a paired validation comparison."""
import json
from io import BytesIO
from pathlib import Path

import joblib
import numpy as np
import xgboost
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

from .audit import atomic_write
from .baseline import feature_transform, load_development, model_pipeline, summarize
from .calibration import reliability
from .split import FEATURES

GRID = {"tree__max_depth": [3, 4], "tree__n_estimators": [100, 220]}
SEED = 42
DRAWS = 2000


class MarginXGBClassifier(XGBClassifier):
    """Expose the binary tree margin for scikit-learn's sigmoid calibrator."""

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        return self.predict(X, output_margin=True)


def challenger() -> Pipeline:
    # Dense output preserves observed numeric zeroes and inactive categories.
    transform = feature_transform().set_params(sparse_threshold=0.0)
    tree = MarginXGBClassifier(objective="binary:logistic", eval_metric="logloss", tree_method="hist",
                         learning_rate=0.05, min_child_weight=5, reg_lambda=1.0,
                         random_state=SEED, n_jobs=1, device="cpu")
    return Pipeline([("features", transform), ("tree", tree)])


def paired_loss(y: np.ndarray, reference: np.ndarray, candidate: np.ndarray) -> dict:
    """Percentile interval for mean challenger minus reference loss per customer."""
    eps = np.finfo(float).eps
    def losses(scores: np.ndarray) -> np.ndarray:
        p = np.clip(scores.astype(float), eps, 1 - eps)
        return np.where(y == 1, -np.log(p), -np.log1p(-p))

    differences = losses(candidate) - losses(reference)
    rng = np.random.default_rng(SEED)
    means = np.empty(DRAWS)
    for i in range(DRAWS):
        means[i] = differences[rng.integers(len(y), size=len(y))].mean()
    low, high = np.quantile(means, [0.025, 0.975])
    return {"mean_delta": float(differences.mean()), "lower_95": float(low), "upper_95": float(high)}


def main() -> None:
    contract, groups = load_development()
    x, y = groups["train"]
    x_val, y_val = groups["validation"]
    search = GridSearchCV(challenger(), GRID, scoring="neg_log_loss", error_score="raise",
                          cv=StratifiedKFold(3, shuffle=True, random_state=SEED), n_jobs=1)
    search.fit(x, y)
    models = {"logistic": model_pipeline().fit(x, y), "xgboost": search.best_estimator_}
    predictions = {k: m.predict_proba(x_val)[:, 1].astype(float) for k, m in models.items()}
    metrics = {}
    for name, scores in predictions.items():
        metrics[name] = {**summarize(y_val, scores), **reliability(y_val, scores)}
    delta = paired_loss(y_val, predictions["logistic"], predictions["xgboost"])
    selected = "xgboost" if delta["upper_95"] < 0 else "logistic"
    report = {
        "source_archive_sha256": contract["source_archive_sha256"],
        "manifest_sha256": contract["manifest_sha256"], "feature_order": list(FEATURES),
        "training_customers": len(y), "validation_customers": len(y_val),
        "xgboost_version": xgboost.__version__, "seed": SEED, "cv_folds": 3,
        "training_cv": [{"params": p, "mean_log_loss": float(-score)}
                        for p, score in zip(search.cv_results_["params"],
                                            search.cv_results_["mean_test_score"], strict=True)],
        "chosen_parameters": search.best_params_, "bootstrap_draws": DRAWS,
        "paired_log_loss_xgb_minus_logistic": delta, "metrics": metrics,
        "validation_selection": selected,
    }
    buffer = BytesIO()
    joblib.dump({"pipeline": models["xgboost"], "comparison": report}, buffer)
    atomic_write(Path("artifacts/xgboost-v1.joblib"), buffer.getvalue())
    atomic_write(Path("reports/uci350-comparison.json"), (json.dumps(report, indent=2) + "\n").encode())
    for k, m in metrics.items():
        print(f"{k}: log loss {m['log_loss']:.6f}, ROC-AUC {m['roc_auc']:.6f}, "
              f"capture {m['capture_at_10pct_capacity']:.2%}")
    print(f"Validation selection: {selected}")


if __name__ == "__main__":
    main()
