"""Compare a native-category CatBoost challenger on development data."""
import json
from itertools import product
from pathlib import Path

import catboost
import numpy as np
from sklearn.metrics import log_loss
from sklearn.model_selection import StratifiedKFold

from .audit import STATUS_MONTH, atomic_write
from .baseline import load_development, summarize
from .calibration import reliability
from .capacity import queue_metrics
from .comparison import DRAWS, SEED, paired_loss
from .segments import capture_difference
from .split import FEATURES
from .xgb_calibration import load_selected_raw

CATEGORIES = [i for i, field in enumerate(FEATURES) if field in STATUS_MONTH]
OPTIONS = dict(learning_rate=0.05, loss_function="Logloss", random_seed=SEED,
               task_type="CPU", boosting_type="Ordered", thread_count=1,
               verbose=False, allow_writing_files=False)


def native_inputs(x):
    values = x.astype(object)
    for i in CATEGORIES:
        codes = x[:, i]
        if not np.isfinite(codes).all() or not np.equal(codes, np.trunc(codes)).all():
            raise ValueError(f"Expected integer repayment codes for {FEATURES[i]}")
        values[:, i] = codes.astype(int).astype(str)
    return values


def train(x, y):
    folds = list(StratifiedKFold(3, shuffle=True, random_state=SEED).split(x, y))
    trials = []
    for depth, iterations in product((3, 4), (100, 220)):
        params = dict(depth=depth, iterations=iterations)
        losses = []
        for fit, check in folds:
            model = catboost.CatBoostClassifier(**OPTIONS, **params, cat_features=CATEGORIES)
            model.fit(x[fit], y[fit])
            losses.append(float(log_loss(y[check], model.predict_proba(x[check])[:, 1])))
        trials.append(dict(params=params, fold_log_losses=losses, mean_log_loss=float(np.mean(losses))))
    best = min(trials, key=lambda row: row["mean_log_loss"])["params"]
    model = catboost.CatBoostClassifier(**OPTIONS, **best, cat_features=CATEGORIES)
    return model.fit(x, y), trials, best


def main():
    contract, groups = load_development()
    x, y = groups["train"]
    val, labels = groups["validation"]
    reference, _ = load_selected_raw(contract)
    model, trials, best = train(native_inputs(x), y)
    raw = reference.predict_proba(val)[:, 1].astype(float)
    candidate = model.predict_proba(native_inputs(val))[:, 1]
    slots = len(labels) // 10
    metrics = {}
    for name, scores in (("xgboost", raw), ("catboost", candidate)):
        metrics[name] = {**summarize(labels, scores), **reliability(labels, scores),
                         "queue": queue_metrics(labels, scores, slots)}
    report = dict(partition="validation", training_accounts=len(y), validation_accounts=len(labels),
                  validation_events=int(labels.sum()), review_slots=slots, feature_order=list(FEATURES),
                  categorical_fields=[FEATURES[i] for i in CATEGORIES], options=OPTIONS,
                  source_archive_sha256=contract["source_archive_sha256"], manifest_sha256=contract["manifest_sha256"],
                  catboost_version=catboost.__version__, reference_model="uci350-xgb-raw-v1",
                  training_cv=trials, chosen_parameters=best, bootstrap_draws=DRAWS, metrics=metrics,
                  paired_log_loss=paired_loss(labels, raw, candidate),
                  paired_capture=capture_difference(labels, raw, candidate, slots))
    atomic_write(Path("reports/uci350-catboost-study.json"), (json.dumps(report, indent=2, allow_nan=False) + "\n").encode())
    print("CatBoost minus XGBoost, validation log loss:", report["paired_log_loss"])


if __name__ == "__main__":
    main()
