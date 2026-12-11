"""Evaluate the frozen raw XGBoost pipeline and validation policy on held-out customers."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from importlib.metadata import version

import xgboost

import numpy as np
from sklearn.metrics import roc_auc_score

from .audit import atomic_write
from .baseline import load_groups, summarize
from .calibration import reliability
from .operating_point import evaluate_bands
from .xgb_calibration import load_selected_raw

# Exact policy file committed before the first holdout evaluation.
POLICY_SHA256 = "fad514ed4f0e193fcd8feed2f9c15ee2442b071f7ef8517a3cad26258d2a9b8e"
HOLDOUT_SHA256 = "0a96b827428e128cc8925638da9c06b53a2bdee040a7ebfcc7c08d3ce455771e"
DRAWS = 2000
SEED = 42


def read_policy(contents: bytes) -> dict:
    if hashlib.sha256(contents).hexdigest() != POLICY_SHA256:
        raise ValueError("Validation policy differs from the frozen operating-point report")
    return json.loads(contents)


def sampling_intervals(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    """Customer bootstrap within each observed outcome class, fixed pipeline and cutoffs."""
    rng = np.random.default_rng(SEED)
    negative, positive = (p[y == value] for value in (0, 1))
    labels = np.repeat([0, 1], [len(negative), len(positive)])
    samples = np.empty((DRAWS, 3))
    for i in range(DRAWS):
        good = rng.choice(negative, len(negative), replace=True)
        bad = rng.choice(positive, len(positive), replace=True)
        scores = np.concatenate((good, bad))
        samples[i] = (roc_auc_score(labels, scores), np.mean((scores - labels) ** 2),
                      np.mean(bad >= threshold))
    bounds = np.quantile(samples, [0.025, 0.975], axis=0).T
    return {name: {"lower": float(low), "upper": float(high)}
            for name, (low, high) in zip(("roc_auc", "brier_score", "recall"), bounds, strict=True)}


def verify_report(path: Path, rebuilt: bytes) -> None:
    published = path.read_bytes()
    if hashlib.sha256(published).hexdigest() != HOLDOUT_SHA256:
        raise ValueError("Published holdout file differs from the release fingerprint")
    if rebuilt != published:
        raise ValueError("Recomputed holdout report differs from the published evaluation")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the published report in place without writing")
    parser.add_argument("--record-replay", action="store_true",
                        help="Verify the locked report and write its replay evidence")
    args = parser.parse_args()
    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    contract, groups = load_groups(("test",))
    model, selected = load_selected_raw(contract)
    for key in ("manifest_sha256", "source_archive_sha256", "feature_order"):
        if selected[key] != policy[key]:
            raise ValueError(f"Model and frozen review policy differ on {key}")
    booster_hash = hashlib.sha256(model.named_steps["tree"].get_booster().save_raw()).hexdigest()
    if booster_hash != policy["booster_sha256"]:
        raise ValueError("Booster differs from the frozen review model")
    x, y = groups["test"]
    counts = contract["partitions"]["test"]
    if len(y) != counts["customers"] or int(y.sum()) != counts["events"]:
        raise ValueError("Held-out cohort differs from the audited split")
    scores = model.predict_proba(x)[:, 1].astype(float)
    review = evaluate_bands(y, scores, np.asarray(policy["cutoffs_low_to_high"]))
    metrics = summarize(y, scores, include_capacity=False)
    report = {
        "partition": "test", "cohort": "October 2005", "model": "raw XGBoost",
        "customers": len(y), "events": int(y.sum()), "policy_sha256": POLICY_SHA256,
        "source_archive_sha256": policy["source_archive_sha256"], "manifest_sha256": policy["manifest_sha256"],
        "booster_sha256": booster_hash, "feature_order": policy["feature_order"],
        "metrics": metrics, "calibration": reliability(y, scores),
        "frozen_validation_cutoffs": policy["cutoffs_low_to_high"], "review": review,
        "bootstrap": {"method": "customer percentile intervals stratified by outcome",
                      "seed": SEED, "draws": DRAWS, "coverage": 0.95,
                      "intervals": sampling_intervals(y, scores, review["threshold"])},
    }
    path = Path("reports/uci350-holdout.json")
    contents = (json.dumps(report, indent=2) + "\n").encode()
    if args.check or args.record_replay:
        verify_report(path, contents)
        print(f"Verified published holdout SHA-256: {HOLDOUT_SHA256}")
    else:
        atomic_write(path, contents)
    if args.record_replay:
        record = {
            "schema_version": 1, "research_id": "uci350-holdout",
            "evidence_type": "verified replay of published JSON",
            "verification": "Byte-for-byte rebuild and pinned release SHA-256",
            "replay_checkout_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "report_path": str(path), "report_sha256": HOLDOUT_SHA256,
            "source_archive_sha256": report["source_archive_sha256"],
            "manifest_sha256": report["manifest_sha256"], "booster_sha256": booster_hash,
            "policy_sha256": POLICY_SHA256, "feature_contract": report["feature_order"],
            "evaluation_cohort": report["cohort"], "partition": report["partition"],
            "validation": "Stratified customer holdout within one historical cohort",
            "prediction_horizon": "Following month", "training_cutoff": None,
            "limitation": "Later customer cohorts were not evaluated.",
            "runtime": {"python": platform.python_version(), "numpy": np.__version__,
                        "scikit-learn": version("scikit-learn"), "xgboost": xgboost.__version__},
            "reproduction_command": "python -m aegis.holdout --record-replay",
        }
        dest = path.with_suffix(".lineage.json")
        atomic_write(dest, (json.dumps(record, indent=2) + "\n").encode())
        print(f"Wrote {dest}")
    print(f"Held out: {len(y)} customers; ROC-AUC {metrics['roc_auc']:.6f}; "
          f"log loss {metrics['log_loss']:.6f}")
    print(f"Frozen threshold {review['threshold']:.8f}; reviewed {review['reviewed']}; "
          f"captured {review['true_positive']}/{int(y.sum())} events")


if __name__ == "__main__":
    main()
