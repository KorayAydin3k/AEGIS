"""Exploratory Taiwan feature-family ablations on development data only."""
import hashlib
import json
from pathlib import Path

import numpy as np

from .audit import BILLS, PAYMENTS, STATUS_MONTH
from .baseline import feature_transform, load_development, summarize
from .comparison import DRAWS, SEED, challenger, paired_loss
from .segments import capture_difference
from .split import FEATURES
from .xgb_calibration import frozen_parameters, load_selected_raw

GROUPS = {"repayment_status": list(STATUS_MONTH), "statements": BILLS,
          "payments": PAYMENTS, "credit_limit": ["LIMIT_BAL"]}


def allocation(scores, slots):
    x = np.asarray(scores, dtype=float)
    if (x.ndim != 1 or not np.isfinite(x).all() or not 0 < slots <= len(x)
            or np.any((x < 0) | (x > 1))):
        raise ValueError("Invalid scores or review budget")
    cutoff = np.partition(x, -slots)[-slots]
    above, tied = x > cutoff, x == cutoff
    return above.astype(float) + tied * ((slots - above.sum()) / tied.sum())


def build():
    contract, groups = load_development()
    train, train_y = groups["train"]
    valid, y = groups["validation"]
    raw = Path("reports/uci350-comparison.json").read_bytes()
    comparison = json.loads(raw)
    params = frozen_parameters(comparison, contract)
    published, _ = load_selected_raw(contract)
    base = published.predict_proba(valid)[:, 1].astype(float)
    metrics = summarize(y, base)
    if any(comparison["metrics"]["xgboost"][k] != v for k, v in metrics.items()):
        raise ValueError("Published validation metrics differ")
    slots = len(y) // 10
    queue = allocation(base, slots)
    results = {}
    for name, excluded in GROUPS.items():
        fields = tuple(f for f in FEATURES if f not in excluded)
        cols = [FEATURES.index(f) for f in fields]
        transform = feature_transform(fields).set_params(sparse_threshold=0.0)
        model = challenger().set_params(features=transform, **params)
        model.fit(train[:, cols], train_y)
        scores = model.predict_proba(valid[:, cols])[:, 1].astype(float)
        new = allocation(scores, slots)
        results[name] = dict(excluded=excluded, inputs=fields, metrics=summarize(y, scores),
                             expected_captured=float(new @ y),
                             displaced_slot_mass=float(np.maximum(queue - new, 0).sum()),
                             log_loss_change=paired_loss(y, base, scores),
                             capture_change=capture_difference(y, base, scores, slots))
    return dict(research_id="uci350-group-ablation", partition="validation",
                outcome_month="2005-10", train_accounts=len(train_y), customers=len(y),
                events=int(y.sum()), slots=slots, expected_captured=float(queue @ y),
                source_archive_sha256=contract["source_archive_sha256"],
                manifest_sha256=contract["manifest_sha256"],
                comparison_sha256=hashlib.sha256(raw).hexdigest(),
                xgboost_version=comparison["xgboost_version"], training_parameters=params,
                design="Exploratory refits with fixed hyperparameters. Candidate minus full model.",
                tie_policy="Fractional allocation at the boundary. Displacement is half the L1 distance.",
                draws=DRAWS, seed=SEED, reference=metrics, experiments=results)


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
