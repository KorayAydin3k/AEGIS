"""Compare multiple incoming batches against the frozen validation cohort.

Each batch is one dated cohort. Reports per-cohort score PSI against validation,
review-queue volume and the delinquency rate implied by the frozen model, ordered
by cohort id. This is population-shift monitoring for one fixed model and one
historical outcome cohort; it does not validate labels or compare cohorts to each
other beyond their individual distance from validation.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from .api import Account, MODEL_ID, load_serving_model
from .audit import STATUS_MONTH, atomic_write
from .baseline import load_groups
from .holdout import POLICY_SHA256, read_policy
from .monitor import compare_bins, feature_profile, PSEUDOCOUNT
from .split import FEATURES


def read_accounts(path: Path) -> np.ndarray:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line, content in enumerate(stream, 1):
            if content.strip():
                try:
                    rows.append(Account.model_validate_json(content).row()[0])
                except Exception as error:
                    raise ValueError(f"Line {line} fails the account input schema") from error
    if not rows:
        raise ValueError("Expected at least one account in the JSON Lines file")
    return np.stack(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, action="append", required=True,
                        help="Unlabeled JSON Lines batch for one cohort; repeat for multiple cohorts")
    parser.add_argument("--cohort-id", action="append",
                        help="Cohort identifier for each --input, in the same order")
    parser.add_argument("--as-of", help="Snapshot date for the report (metadata only)")
    args = parser.parse_args()
    if args.cohort_id is not None and len(args.cohort_id) != len(args.input):
        parser.error("--cohort-id must match the number of --input files")

    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    split, groups = load_groups(("validation",))
    if split["manifest_sha256"] != policy["manifest_sha256"]:
        raise ValueError("Reference cohort differs from the frozen review policy")
    ref = groups["validation"][0]
    model = load_serving_model()
    ref_scores = model.pipeline.predict_proba(ref)[:, 1].astype(float)
    ref_reviewed = int(np.count_nonzero(ref_scores >= model.threshold))

    score_cutoffs = np.asarray(policy["cutoffs_low_to_high"])
    cohorts = []
    for index, path in enumerate(args.input):
        cohort_id = args.cohort_id[index] if args.cohort_id else f"cohort-{index + 1}"
        current = read_accounts(path)
        current_scores = model.pipeline.predict_proba(current)[:, 1].astype(float)
        score = compare_bins(ref_scores, current_scores, score_cutoffs)
        if score["reference_counts"] != [band["customers"] for band in policy["results"]["bands"]]:
            raise ValueError("Validation prediction counts differ from the frozen reference")
        current_reviewed = int(np.count_nonzero(current_scores >= model.threshold))
        cohorts.append({
            "cohort_id": cohort_id,
            "customers": int(len(current)),
            "mean_prediction": float(current_scores.mean()),
            "implied_event_fraction": float(current_scores.mean()),
            "reviewed": current_reviewed,
            "review_fraction": current_reviewed / len(current),
            "score_psi": score["psi"],
            "score": score,
        })
    cohorts.sort(key=lambda item: item["cohort_id"])

    report = {
        "model_id": MODEL_ID,
        "policy_sha256": POLICY_SHA256,
        "booster_sha256": policy["booster_sha256"],
        "manifest_sha256": split["manifest_sha256"],
        "reference": "UCI 350 validation (October 2005 outcome cohort)",
        "reference_customers": int(len(ref)),
        "reference_reviewed": ref_reviewed,
        "pseudocount_per_bin": PSEUDOCOUNT,
        "as_of": args.as_of,
        "cohorts": cohorts,
    }
    content = json.dumps(report, indent=2, allow_nan=False)
    print(content)


if __name__ == "__main__":
    main()
