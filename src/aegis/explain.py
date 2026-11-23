"""Explain the selected raw XGBoost prediction on its binary margin scale."""
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
from scipy.special import expit
from sklearn.pipeline import Pipeline
from xgboost import DMatrix

from .audit import STATUS_MONTH, atomic_write
from .baseline import load_development, summarize
from .split import FEATURES


def source_columns(encoded_names: list[str]) -> list[int]:
    """Map fitted transformer output names to the 19 ordered workbook fields."""
    columns = []
    for name in encoded_names:
        block, _, term = name.partition("__")
        if block == "repayment_status":
            field, separator, _ = term.rpartition("_")
            if not separator or field not in STATUS_MONTH:
                raise ValueError(f"Unknown repayment feature {name}")
        elif block == "amounts" and term in FEATURES and term not in STATUS_MONTH:
            field = term
        else:
            raise ValueError(f"Unknown transformed feature {name}")
        columns.append(FEATURES.index(field))
    if set(columns) != set(range(len(FEATURES))):
        raise ValueError("Incomplete explanation feature map")
    return columns


def explain_rows(pipeline: Pipeline, x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    transform = pipeline.named_steps["features"]
    matrix = transform.transform(x)
    columns = source_columns(transform.get_feature_names_out(FEATURES))
    booster = pipeline.named_steps["tree"].get_booster()
    shap = booster.predict(DMatrix(matrix), pred_contribs=True, approx_contribs=False)
    if shap.shape != (len(x), len(columns) + 1):
        raise ValueError("Unexpected SHAP output shape")
    grouped = np.zeros((len(x), len(FEATURES)))
    for j, source in enumerate(columns):
        grouped[:, source] += shap[:, j]
    base = shap[:, -1].astype(float)
    margin = pipeline.decision_function(x).astype(float)
    pd = pipeline.predict_proba(x)[:, 1].astype(float)
    reconstructed = base + grouped.sum(axis=1)
    if (not np.allclose(reconstructed, margin, rtol=0, atol=1e-5)
            or not np.allclose(expit(reconstructed), pd, rtol=0, atol=1e-6)):
        raise ValueError("SHAP contributions failed to reconstruct the selected model")
    return base, grouped, margin, pd


def main() -> None:
    contract, groups = load_development()
    x, y = groups["validation"]
    artifact = joblib.load("artifacts/selected-xgboost-v1.joblib")
    selected = artifact["validation_report"]
    report_path = Path("reports/uci350-xgb-calibration.json")
    frozen = json.loads(report_path.read_text())
    if (selected != frozen or selected["validation_selection"] != "raw"
            or selected["feature_order"] != list(FEATURES)
            or any(selected[k] != contract[k] for k in ("manifest_sha256", "source_archive_sha256"))):
        raise ValueError("Expected the selected raw XGBoost model and matching split")
    model = artifact["pipeline"]
    base, grouped, margin, pd = explain_rows(model, x)
    if summarize(y, pd)["log_loss"] != selected["models"]["raw"]["log_loss"]:
        raise ValueError("Model score differs from the selection report")
    importance = np.abs(grouped).mean(axis=0)
    global_table = [{"feature": FEATURES[j], "mean_abs_log_odds": float(importance[j])}
                    for j in np.argsort(-importance, kind="stable")]
    order = np.argsort(pd, kind="stable")
    examples = []
    for percentile in (10, 50, 90):
        i = order[(len(pd) - 1) * percentile // 100]
        examples.append({
            "validation_score_percentile": percentile, "predicted_probability": float(pd[i]),
            "base_log_odds": float(base[i]), "predicted_log_odds": float(margin[i]),
            "contributions": [{"feature": FEATURES[j], "log_odds": float(grouped[i, j])}
                              for j in np.argsort(-np.abs(grouped[i]), kind="stable")],
        })
    reconstructed = base + grouped.sum(axis=1)
    report = {
        "validation_customers": len(x), "manifest_sha256": contract["manifest_sha256"],
        "source_archive_sha256": contract["source_archive_sha256"],
        "selection_report_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
        "booster_sha256": hashlib.sha256(model.named_steps["tree"].get_booster().save_raw()).hexdigest(),
        "explanation_method": "native exact TreeSHAP, encoded-column contributions summed by source field",
        "max_abs_margin_error": float(np.max(np.abs(reconstructed - margin))),
        "max_abs_probability_error": float(np.max(np.abs(expit(reconstructed) - pd))),
        "global_importance": global_table, "local_examples": examples,
    }
    atomic_write(Path("reports/uci350-explanations.json"), (json.dumps(report, indent=2) + "\n").encode())
    print(f"Explained {len(x):,} validation predictions. Leading field: {global_table[0]['feature']}")
    print(f"Maximum absolute probability reconstruction error: {report['max_abs_probability_error']:.2e}")


if __name__ == "__main__":
    main()
