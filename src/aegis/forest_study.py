"""Fixed random forest challenger on the published development partitions."""
import json
from pathlib import Path

from sklearn import __version__ as sklearn_version
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import make_pipeline

from .audit import atomic_write
from .baseline import feature_transform, load_development, summarize
from .calibration import reliability
from .capacity import queue_metrics
from .comparison import DRAWS, SEED, paired_loss
from .segments import capture_difference
from .split import FEATURES
from .xgb_calibration import load_selected_raw


def main():
    contract, groups = load_development()
    x, y = groups["train"]
    val, labels = groups["validation"]
    params = dict(n_estimators=400, min_samples_leaf=20, max_features="sqrt",
                  random_state=SEED, n_jobs=2)
    forest = make_pipeline(feature_transform(), RandomForestClassifier(**params))
    forest.fit(x, y)
    reference, _ = load_selected_raw(contract)
    raw = reference.predict_proba(val)[:, 1].astype(float)
    candidate = forest.predict_proba(val)[:, 1]
    slots = len(labels) // 10
    metrics = {}
    for name, scores in (("xgboost", raw), ("forest", candidate)):
        metrics[name] = {**summarize(labels, scores), **reliability(labels, scores),
                         "queue": queue_metrics(labels, scores, slots)}
    report = dict(partition="validation", train_accounts=len(y), validation_accounts=len(labels),
                  review_slots=slots, events=int(labels.sum()), parameters=params,
                  sklearn_version=sklearn_version, feature_order=list(FEATURES),
                  source_archive_sha256=contract["source_archive_sha256"],
                  manifest_sha256=contract["manifest_sha256"], bootstrap_draws=DRAWS,
                  paired_log_loss=paired_loss(labels, raw, candidate),
                  paired_capture=capture_difference(labels, raw, candidate, slots), metrics=metrics)
    atomic_write(Path("reports/uci350-forest-study.json"),
                 (json.dumps(report, indent=2, allow_nan=False) + "\n").encode())


if __name__ == "__main__":
    main()
