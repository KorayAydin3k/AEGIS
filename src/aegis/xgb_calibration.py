"""Select a probability mapping for the frozen XGBoost challenger on validation."""
import json
from io import BytesIO
from pathlib import Path

import joblib
import numpy as np
import sklearn
import xgboost
from sklearn.calibration import CalibratedClassifierCV
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline

from .audit import atomic_write
from .baseline import load_development, summarize
from .calibration import reliability, reliability_chart
from .comparison import DRAWS, GRID, SEED, challenger, paired_loss
from .split import FEATURES

FOLDS = 5


def frozen_parameters(comparison: dict, contract: dict) -> dict:
    for key in ("source_archive_sha256", "manifest_sha256"):
        if comparison[key] != contract[key]:
            raise ValueError(f"Comparison and current split differ on {key}.")
    if (comparison["validation_selection"] != "xgboost"
            or comparison["feature_order"] != list(FEATURES)
            or comparison["xgboost_version"] != xgboost.__version__):
        raise ValueError("Challenger selection, features or XGBoost version differ.")
    params = comparison["chosen_parameters"]
    if params.keys() != GRID.keys() or any(params[k] not in values for k, values in GRID.items()):
        raise ValueError("Selected parameters fall outside the frozen search grid.")
    return params


def fit_candidates(x_train: np.ndarray, y_train: np.ndarray, params: dict) -> dict:
    folds = StratifiedKFold(FOLDS, shuffle=True, random_state=SEED)
    sigmoid = CalibratedClassifierCV(challenger().set_params(**params), method="sigmoid",
                                     cv=folds, ensemble=False, n_jobs=1)
    sigmoid.fit(x_train, y_train)
    return {"raw": sigmoid.calibrated_classifiers_[0].estimator, "sigmoid": sigmoid}


def load_selected_raw(contract: dict) -> tuple[Pipeline, dict]:
    artifact = joblib.load("artifacts/selected-xgboost-v1.joblib")
    selected = artifact["validation_report"]
    report_path = Path("reports/uci350-xgb-calibration.json")
    frozen = json.loads(report_path.read_text())
    if (selected != frozen or selected["validation_selection"] != "raw"
            or selected["feature_order"] != list(FEATURES)
            or any(selected[k] != contract[k] for k in ("manifest_sha256", "source_archive_sha256"))):
        raise ValueError("Expected the selected raw XGBoost model and matching split")
    return artifact["pipeline"], selected


def main() -> None:
    contract, groups = load_development()
    comparison = json.loads(Path("reports/uci350-comparison.json").read_text())
    params = frozen_parameters(comparison, contract)
    x_train, y_train = groups["train"]
    x_val, y_val = groups["validation"]
    models = fit_candidates(x_train, y_train, params)
    predictions = {k: m.predict_proba(x_val)[:, 1].astype(float) for k, m in models.items()}
    metrics = {k: {**summarize(y_val, p), **reliability(y_val, p)} for k, p in predictions.items()}
    for key in ("log_loss", "brier_score", "roc_auc"):
        if not np.isclose(metrics["raw"][key], comparison["metrics"]["xgboost"][key],
                          rtol=0, atol=1e-6):
            raise ValueError(f"Raw XGBoost failed to reproduce the comparison's {key}.")
    delta = paired_loss(y_val, predictions["raw"], predictions["sigmoid"])
    selected = "sigmoid" if delta["upper_95"] < 0 else "raw"
    report = {
        "source_archive_sha256": contract["source_archive_sha256"],
        "manifest_sha256": contract["manifest_sha256"], "feature_order": list(FEATURES),
        "xgboost_version": xgboost.__version__, "sklearn_version": sklearn.__version__,
        "chosen_parameters": params, "calibration_input": "out-of-fold binary tree margin",
        "folds": FOLDS, "seed": SEED, "training_customers": len(y_train),
        "validation_customers": len(y_val), "models": metrics, "bootstrap_draws": DRAWS,
        "paired_log_loss_sigmoid_minus_raw": delta, "validation_selection": selected,
    }
    buffer = BytesIO()
    joblib.dump({"pipeline": models[selected], "validation_report": report}, buffer)
    atomic_write(Path("artifacts/selected-xgboost-v1.joblib"), buffer.getvalue())
    atomic_write(Path("reports/uci350-xgb-calibration.png"), reliability_chart(metrics))
    atomic_write(Path("reports/uci350-xgb-calibration.json"), (json.dumps(report, indent=2) + "\n").encode())
    for name, m in metrics.items():
        print(f"{name}: log loss {m['log_loss']:.6f}, Brier {m['brier_score']:.6f}, "
              f"ECE {m['ece_10_fixed_bins']:.6f}")
    print(f"Validation selection: {selected}")


if __name__ == "__main__":
    main()
