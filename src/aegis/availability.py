"""Measure the value of September inputs within the frozen October validation cohort."""
import json
from pathlib import Path

from .audit import atomic_write
from .baseline import feature_transform, load_development, summarize
from .comparison import challenger, paired_loss
from .segments import capture_difference
from .split import FEATURES
from .xgb_calibration import frozen_parameters, load_selected_raw

EXCLUSIONS = {
    "without_september_status": ("PAY_0",),
    "without_september_monthly_fields": ("PAY_0", "BILL_AMT1", "PAY_AMT1"),
}


def main() -> None:
    contract, groups = load_development()
    comparison = json.loads(Path("reports/uci350-comparison.json").read_text())
    params = frozen_parameters(comparison, contract)
    published, _ = load_selected_raw(contract)
    train, train_y = groups["train"]
    validation, y = groups["validation"]
    reference = published.predict_proba(validation)[:, 1].astype(float)
    metrics = summarize(y, reference)
    if any(metrics[k] != comparison["metrics"]["xgboost"][k] for k in metrics):
        raise ValueError("Full-input scores differ from published validation metrics")
    results = {}
    for name, excluded in EXCLUSIONS.items():
        fields = tuple(f for f in FEATURES if f not in excluded)
        columns = [FEATURES.index(f) for f in fields]
        model = challenger().set_params(features=feature_transform(fields).set_params(sparse_threshold=0.0), **params)
        model.fit(train[:, columns], train_y)
        scores = model.predict_proba(validation[:, columns])[:, 1].astype(float)
        results[name] = {"inputs": fields, "excluded": excluded, "metrics": summarize(y, scores),
                         "log_loss_change": paired_loss(y, reference, scores),
                         "capture_change": capture_difference(y, reference, scores)}
    report = {"design": "within-cohort information availability sensitivity", "outcome_month": "2005-10",
              "partition": "validation", "train_accounts": len(train_y), "validation_accounts": len(y),
              "source_archive_sha256": contract["source_archive_sha256"], "manifest_sha256": contract["manifest_sha256"],
              "training_parameters": params, "reference": metrics, "experiments": results}
    atomic_write(Path("reports/uci350-availability.json"), (json.dumps(report, indent=2) + "\n").encode())
    for name, run in results.items():
        print(f"{name}: ROC-AUC {run['metrics']['roc_auc']:.4f}, log loss {run['metrics']['log_loss']:.4f}")


if __name__ == "__main__":
    main()
