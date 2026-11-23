"""Compare an unlabeled batch with the frozen validation cohort."""
import argparse
import json
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from .api import Account, MODEL_ID, load_serving_model
from .audit import STATUS_MONTH, atomic_write
from .baseline import load_groups
from .holdout import POLICY_SHA256, read_policy
from .split import FEATURES

PSEUDOCOUNT = 0.5


def compare_bins(ref: np.ndarray, current: np.ndarray, edges: np.ndarray) -> dict:
    """Bin equality on the right; retain tail bins and smooth counts before normalizing."""
    if (edges.ndim != 1 or not np.isfinite(edges).all() or np.any(np.diff(edges) <= 0)
            or any(v.ndim != 1 or not len(v) or not np.isfinite(v).all() for v in (ref, current))):
        raise ValueError("Expected nonempty finite samples and strictly increasing finite cutoffs")
    bins = len(edges) + 1
    counts = [np.bincount(np.searchsorted(edges, v, side="right"), minlength=bins)
              for v in (ref, current)]
    expected, actual = [(c + PSEUDOCOUNT) / (c.sum() + bins * PSEUDOCOUNT) for c in counts]
    return {"cutoffs": edges.tolist(), "reference_counts": counts[0].tolist(),
            "current_counts": counts[1].tolist(), "psi": float(np.sum((actual - expected) * np.log(actual / expected)))}


def feature_profile(name: str, reference: np.ndarray, current: np.ndarray) -> dict:
    if name in STATUS_MONTH:
        # Integer codes -2 through 9, with a distinct bin for each.
        if any(not np.isin(sample, np.arange(-2, 10)).all() for sample in (reference, current)):
            raise ValueError(f"Invalid repayment code in {name}")
        edges = np.arange(-1, 10)
    else:
        edges = np.unique(np.sort(reference)[len(reference) * np.arange(1, 10) // 10])
    result = compare_bins(reference, current, edges)
    result.update(reference_min=float(reference.min()), reference_max=float(reference.max()),
                  current_outside_reference_range=int(np.count_nonzero(
                      (current < reference.min()) | (current > reference.max()))))
    return result


def read_accounts(path: Path) -> np.ndarray:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line, content in enumerate(stream, 1):
            if content.strip():
                try:
                    rows.append(Account.model_validate_json(content).row()[0])
                except ValidationError as error:
                    raise ValueError(f"Line {line} fails the account input schema") from error
    if not rows:
        raise ValueError("Expected at least one account in the JSON Lines file")
    return np.stack(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Unlabeled JSON Lines batch; write aggregate JSON to stdout")
    args = parser.parse_args()
    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    names = ("validation",) if args.input else ("validation", "test")
    split, groups = load_groups(names)
    if split["manifest_sha256"] != policy["manifest_sha256"]:
        raise ValueError("Reference cohort differs from the frozen review policy")
    ref = groups["validation"][0]
    current = read_accounts(args.input) if args.input else groups["test"][0]
    model = load_serving_model()
    ref_scores, new_scores = [model.pipeline.predict_proba(batch)[:, 1].astype(float) for batch in (ref, current)]
    score = compare_bins(ref_scores, new_scores, np.asarray(policy["cutoffs_low_to_high"]))
    if score["reference_counts"] != [band["customers"] for band in policy["results"]["bands"]]:
        raise ValueError("Validation prediction counts differ from the frozen reference")
    features = {name: feature_profile(name, ref[:, i], current[:, i]) for i, name in enumerate(FEATURES)}
    report = {
        "model_id": MODEL_ID, "policy_sha256": POLICY_SHA256, "booster_sha256": policy["booster_sha256"],
        "manifest_sha256": split["manifest_sha256"], "reference": "UCI 350 validation",
        "comparison": "user-supplied batch" if args.input else "UCI 350 test, same October 2005 outcome cohort",
        "reference_customers": len(ref), "current_customers": len(current), "pseudocount_per_bin": PSEUDOCOUNT,
        "threshold": model.threshold, "reference_reviewed": int(np.count_nonzero(ref_scores >= model.threshold)),
        "current_reviewed": int(np.count_nonzero(new_scores >= model.threshold)), "score": score, "features": features,
    }
    content = json.dumps(report, indent=2, allow_nan=False)
    if args.input:
        print(content)
    else:
        atomic_write(Path("reports/uci350-monitoring.json"), (content + "\n").encode())
        print(f"Validation vs test: {len(ref)} vs {len(current)} customers; score PSI {score['psi']:.6f}")
        print(f"Review queue: {report['reference_reviewed']} vs {report['current_reviewed']}")


if __name__ == "__main__":
    main()
