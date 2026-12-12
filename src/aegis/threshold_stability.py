"""Explore review threshold stability on Taiwan development validation only."""
import hashlib
import json
from pathlib import Path

import numpy as np

from .comparison import DRAWS, SEED
from .holdout import POLICY_SHA256
from .operating_point import validation_edges
from .segments import validation_scores


def summarize(scores, labels, cutoff, frozen):
    selected = scores >= cutoff
    events = int(labels.sum())
    captured = int(labels[selected].sum())
    return dict(reviewed=int(selected.sum()), captured=captured,
                changed=int(np.count_nonzero(selected != (scores >= frozen))),
                capture=captured / events if events else None)


def analyze(scores, labels, status, frozen, draws=DRAWS, seed=SEED):
    if validation_edges(scores)[-1] != frozen:
        raise ValueError("Frozen threshold differs from validation scores")
    if (labels.shape != scores.shape or status.shape != scores.shape
            or not np.isin(labels, (0, 1)).all() or not np.isfinite(status).all()):
        raise ValueError("Invalid labels or repayment codes")
    rng = np.random.default_rng(seed)
    cutoffs = np.array([validation_edges(rng.choice(scores, size=len(scores)))[-1]
                        for _ in range(draws)])
    groups = {}
    masks = {"all": np.ones(len(scores), dtype=bool), "below_2": status < 2, "at_least_2": status >= 2}
    for name, mask in masks.items():
        x, y = scores[mask], labels[mask]
        shifts = []
        for pp in (-2, -1, 0, 1, 2):
            cutoff = frozen + pp / 100
            shifts.append(dict(shift_pp=pp, cutoff=cutoff, **summarize(x, y, cutoff, frozen)))
        # Reapply each estimated cutoff to the same original customers, including ties.
        counts = len(x) - np.searchsorted(np.sort(x), cutoffs, side="left")
        groups[name] = dict(customers=len(x), events=int(y.sum()), shifts=shifts,
                            reviewed_percentiles=np.quantile(counts, [.025, .5, .975], method="nearest").tolist())
    return dict(draws=draws, seed=seed, threshold=frozen, groups=groups,
                cutoff_percentiles=np.quantile(cutoffs, [.025, .5, .975], method="nearest").tolist())


def build():
    contract, policy, status, y, _, scores, _ = validation_scores()
    raw = Path("reports/uci350-capacity.json").read_bytes()
    capacity = json.loads(raw)
    if (capacity["partition"] != "validation" or capacity["outcome_month"] != "2005-10"
            or capacity["customers"] != len(y) or capacity["events"] != int(y.sum())
            or capacity["manifest_sha256"] != contract["manifest_sha256"]
            or capacity["booster_sha256"] != policy["booster_sha256"]):
        raise ValueError("Capacity study does not match validation inputs")
    result = analyze(scores, y, status, policy["results"]["threshold"])
    base = result["groups"]["all"]["shifts"][2]
    if (base["reviewed"], base["captured"]) != (policy["results"]["reviewed"], policy["results"]["true_positive"]):
        raise ValueError("Frozen review counts differ")
    return dict(research_id="uci350-threshold-stability", partition="validation", outcome_month="2005-10",
                source_archive_sha256=contract["source_archive_sha256"], policy_sha256=POLICY_SHA256,
                manifest_sha256=contract["manifest_sha256"], booster_sha256=policy["booster_sha256"],
                capacity_sha256=hashlib.sha256(raw).hexdigest(),
                design="Resample validation customers with replacement. Recompute the top-decile cutoff and "
                       "apply it to the original validation scores including ties. The fitted model stays fixed.",
                percentiles=[2.5, 50, 97.5], **result)


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
