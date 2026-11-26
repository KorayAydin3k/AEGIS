"""Train on the frozen training partition and report validation metrics."""
import csv
import hashlib
import json
import warnings
from collections.abc import Iterable, Mapping
from io import BytesIO, StringIO
from pathlib import Path

import joblib
import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.compose import ColumnTransformer
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .audit import ARCHIVE_SHA, STATUS_MONTH, TARGET, atomic_write, read_workbook, workbook_rows
from .split import FEATURES


def read_partitions(contents: bytes, contract: dict) -> dict[int, str]:
    if hashlib.sha256(contents).hexdigest() != contract["manifest_sha256"]:
        raise ValueError("Split manifest differs from the frozen report.")
    if contract["source_archive_sha256"] != ARCHIVE_SHA or contract["candidate_inputs_at_september_close"] != list(FEATURES):
        raise ValueError("Workbook or feature contract differs from the frozen report.")
    result = {}
    for row in csv.DictReader(StringIO(contents.decode("ascii"))):
        customer = int(row["customer_id"])
        partition = row["partition"]
        if customer in result or partition not in {"train", "validation", "test"}:
            raise ValueError("Invalid partition assignment.")
        result[customer] = partition
    return result


def partition_data(rows: Iterable[Mapping], partitions: dict[int, str], names: tuple[str, ...]) -> dict:
    groups = {name: ([], []) for name in names}
    seen = set()
    for row in rows:
        customer = int(row["ID"])
        if customer in seen or customer not in partitions:
            raise ValueError("Workbook and manifest IDs differ.")
        seen.add(customer)
        group = partitions[customer]
        if group not in groups:
            continue
        inputs, labels = groups[group]
        inputs.append([row[name] for name in FEATURES])
        labels.append(int(row[TARGET]))
    if seen != partitions.keys():
        raise ValueError("Manifest contains unmatched IDs.")
    return {name: (np.asarray(x), np.asarray(y)) for name, (x, y) in groups.items()}


def development_data(rows: Iterable[Mapping], partitions: dict[int, str]) -> dict:
    return partition_data(rows, partitions, ("train", "validation"))


def feature_transform(fields: tuple[str, ...] = FEATURES) -> ColumnTransformer:
    categorical = [i for i, name in enumerate(fields) if name in STATUS_MONTH]
    numeric = [i for i, name in enumerate(fields) if name not in STATUS_MONTH]
    return ColumnTransformer([
        ("repayment_status", OneHotEncoder(handle_unknown="ignore"), categorical),
        ("amounts", StandardScaler(), numeric),
    ])


def model_pipeline():
    return make_pipeline(feature_transform(), LogisticRegression(
        C=1.0, solver="liblinear", max_iter=1000, tol=1e-6, random_state=42,
    ))


def capacity_capture(y: np.ndarray, p: np.ndarray, slots: int | None = None) -> float:
    # Include a proportional share of tied scores at the review boundary.
    k = max(1, len(y) // 10) if slots is None else slots
    if not 1 <= k <= len(y):
        raise ValueError("Review slots must be between one and the cohort size")
    cutoff = np.partition(p, len(y) - k)[-k]
    above, tied = p > cutoff, p == cutoff
    share = (k - int(above.sum())) / int(tied.sum())
    captured = y[above].sum() + share * y[tied].sum()
    return float(captured / y.sum())


def summarize(y: np.ndarray, p: np.ndarray, *, include_capacity: bool = True) -> dict:
    metrics = {
        "roc_auc": roc_auc_score(y, p), "average_precision": average_precision_score(y, p),
        "brier_score": brier_score_loss(y, p), "log_loss": log_loss(y, p),
        "mean_prediction": p.mean(), "observed_fraction": y.mean(),
    }
    if include_capacity:
        metrics["capture_at_10pct_capacity"] = capacity_capture(y, p)
    return {key: round(float(value), 8) for key, value in metrics.items()}


def load_groups(names: tuple[str, ...]) -> tuple[dict, dict]:
    contract = json.loads(Path("reports/uci350-split.json").read_text())
    manifest = Path("data/processed/customer-splits.csv").read_bytes()
    partitions = read_partitions(manifest, contract)
    rows = workbook_rows(read_workbook(Path("data/raw/uci-350.zip")))
    return contract, partition_data(rows, partitions, names)


def load_development() -> tuple[dict, dict]:
    return load_groups(("train", "validation"))


def main() -> None:
    contract, groups = load_development()
    x_train, y_train = groups["train"]
    x_val, y_val = groups["validation"]
    model = model_pipeline()
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(x_train, y_train)
    reference = np.full(len(y_val), y_train.mean())
    logistic = model.predict_proba(x_val)[:, 1]
    report = {
        "source_archive_sha256": ARCHIVE_SHA, "manifest_sha256": contract["manifest_sha256"],
        "sklearn_version": sklearn_version, "feature_order": list(FEATURES),
        "training_customers": len(y_train), "validation_customers": len(y_val),
        "reference": summarize(y_val, reference), "logistic": summarize(y_val, logistic),
    }
    buffer = BytesIO()
    joblib.dump({"pipeline": model, "validation_report": report}, buffer)
    atomic_write(Path("artifacts/baseline-v1.joblib"), buffer.getvalue())
    output = (json.dumps(report, indent=2) + "\n").encode()
    atomic_write(Path("reports/uci350-baseline.json"), output)
    print(json.dumps({k: report[k] for k in ("reference", "logistic")}, indent=2))


if __name__ == "__main__":
    main()
