"""Training customer bootstrap, conditional on a fixed Taiwan validation cohort."""
import hashlib
import json
from pathlib import Path

import numpy as np

from .baseline import load_development, summarize
from .comparison import SEED, challenger
from .group_ablation import allocation
from .xgb_calibration import frozen_parameters, load_selected_raw

REFITS = 100


def draws(labels, count, seed):
    """Sample within training outcome classes, preserving the original class counts."""
    y = np.asarray(labels)
    if y.ndim != 1 or set(np.unique(y)) != {0, 1} or count < 1:
        raise ValueError("Both binary training classes and positive refit count required")
    rng = np.random.Generator(np.random.PCG64(seed))
    groups = [np.flatnonzero(y == label) for label in (0, 1)]
    for _ in range(count):
        idx = np.arange(len(y))
        for group in groups:
            idx[group] = rng.choice(group, len(group), replace=True)
        yield idx


def measure(y, scores, reference, slots):
    weights = allocation(scores, slots)
    if weights.shape != reference.shape or not np.isclose(reference.sum(), slots):
        raise ValueError("Incompatible reference queue")
    metrics = summarize(y, scores, include_capacity=False)
    return dict(captured=float(weights @ y), displaced=float(abs(weights - reference).sum() / 2),
                log_loss=metrics["log_loss"], roc_auc=metrics["roc_auc"],
                brier=metrics["brier_score"], average_precision=metrics["average_precision"])


def build():
    contract, groups = load_development()
    train, labels = groups["train"]
    valid, y = groups["validation"]
    raw = Path("reports/uci350-comparison.json").read_bytes()
    comparison = json.loads(raw)
    params = frozen_parameters(comparison, contract)
    model, _ = load_selected_raw(contract)
    scores = model.predict_proba(valid)[:, 1].astype(float)
    if any(comparison["metrics"]["xgboost"][k] != v for k, v in summarize(y, scores).items()):
        raise ValueError("Published validation reference differs")
    slots = len(y) // 10
    queue = allocation(scores, slots)
    base = measure(y, scores, queue, slots)
    runs = []
    for idx in draws(labels, REFITS, SEED):
        fit = challenger().set_params(**params).fit(train[idx], labels[idx])
        p = fit.predict_proba(valid)[:, 1].astype(float)
        runs.append(measure(y, p, queue, slots))
    summary = {key: np.percentile([r[key] for r in runs], [5, 50, 95], method="linear").tolist()
               for key in base}
    return dict(research_id="uci350-refit-stability", partition="validation", outcome_month="2005-10",
                source_archive_sha256=contract["source_archive_sha256"], manifest_sha256=contract["manifest_sha256"],
                comparison_sha256=hashlib.sha256(raw).hexdigest(), training_parameters=params,
                xgboost_version=comparison["xgboost_version"], numpy_version=np.__version__,
                train_accounts=len(labels), train_events=int(labels.sum()), customers=len(y), events=int(y.sum()),
                slots=slots, seed=SEED, refits=REFITS, reference=base, percentiles=[5, 50, 95],
                design="Outcome-stratified training bootstrap. Refit preprocessing and XGBoost with fixed settings.",
                queue="Fractional boundary ties. Displaced slots equal half the L1 distance from the published queue.",
                scope="Empirical refit spread on the same validation customers. No temporal inference.",
                summary=summary, runs=runs)


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
