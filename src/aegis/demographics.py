"""Aggregate audit of a fixed review policy on the historical validation accounts."""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest
from sklearn.metrics import roc_auc_score

from .audit import TARGET, atomic_write, read_workbook, workbook_rows
from .baseline import read_partitions
from .calibration import reliability
from .holdout import POLICY_SHA256, read_policy
from .split import FEATURES
from .xgb_calibration import load_selected_raw


def proportion(numerator: int, denominator: int) -> dict:
    if not denominator:
        return {"count": numerator, "denominator": 0, "rate": None, "wilson_95": None}
    ci = binomtest(numerator, denominator).proportion_ci(method="wilson")
    return {"count": numerator, "denominator": denominator, "rate": numerator / denominator,
            "wilson_95": [float(ci.low), float(ci.high)]}


def audit_groups(row: dict) -> dict[str, str]:
    age = int(row["AGE"])
    age_group = "under 30" if age < 30 else "30-39" if age < 40 else "40-49" if age < 50 else "50+"
    education = int(row["EDUCATION"])
    return {"recorded_sex": {1: "male", 2: "female"}.get(row["SEX"], "unknown code"),
            "age": age_group,
            "education": f"code {education}" if education in (1, 2, 3, 4) else "undocumented codes"}


def evaluate(y: np.ndarray, scores: np.ndarray, threshold: float, total_flagged: int) -> dict:
    calibration = reliability(y, scores)
    n, events = len(y), int(y.sum())
    flag = scores >= threshold
    flagged, tp = int(flag.sum()), int(y[flag].sum())
    return {"accounts": n, "events": events, "mean_prediction": float(scores.mean()),
            "observed_rate": events / n, "mean_prediction_minus_observed": float(scores.mean() - events / n),
            "ece_10_fixed_bins": calibration["ece_10_fixed_bins"],
            "brier_score": float(np.mean((scores - y) ** 2)),
            "roc_auc": float(roc_auc_score(y, scores)) if 0 < events < n else None,
            "selection": proportion(flagged, n), "share_of_queue": proportion(flagged, total_flagged),
            "false_positive": proportion(flagged - tp, n - events),
            "false_negative": proportion(events - tp, events)}


def main() -> None:
    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    split = json.loads(Path("reports/uci350-split.json").read_text())
    assignments = read_partitions(Path("data/processed/customer-splits.csv").read_bytes(), split)
    rows = [r for r in workbook_rows(read_workbook(Path("data/raw/uci-350.zip")))
            if assignments[int(r["ID"])] == "validation"]
    ids = {int(r["ID"]) for r in rows}
    if len(ids) != len(rows) or ids != {i for i, group in assignments.items() if group == "validation"}:
        raise ValueError("Audit accounts differ from the validation manifest")
    model, _ = load_selected_raw(split)
    booster = hashlib.sha256(model.named_steps["tree"].get_booster().save_raw()).hexdigest()
    if booster != policy["booster_sha256"] or split["manifest_sha256"] != policy["manifest_sha256"]:
        raise ValueError("Audit model or assignments differ from the frozen policy")
    scores = model.predict_proba(np.array([[r[f] for f in FEATURES] for r in rows]))[:, 1].astype(float)
    y = np.array([int(r[TARGET]) for r in rows])
    threshold = policy["cutoffs_low_to_high"][-1]
    flag = scores >= threshold
    if (int(flag.sum()), int(y[flag].sum()), int(y.sum())) != (
            policy["results"]["reviewed"], policy["results"]["true_positive"], policy["events"]):
        raise ValueError("Audit totals differ from the published validation results")
    groups = [audit_groups(r) for r in rows]
    result = {}
    for field in groups[0]:
        values = np.array([g[field] for g in groups])
        result[field] = {}
        for category in np.unique(values):
            mask = values == category
            result[field][str(category)] = evaluate(y[mask], scores[mask], threshold, int(flag.sum()))
    report = {"partition": "validation", "outcome_month": "2005-10", "accounts": len(rows),
              "flagged": int(flag.sum()), "events": int(y.sum()), "threshold": threshold,
              "policy_sha256": POLICY_SHA256, "booster_sha256": booster,
              "manifest_sha256": split["manifest_sha256"], "source_archive_sha256": split["source_archive_sha256"],
              "groups": result}
    atomic_write(Path("reports/uci350-demographics.json"), (json.dumps(report, indent=2) + "\n").encode())
    print(f"Audited {len(rows):,} validation accounts across {len(result)} demographic dimensions.")


if __name__ == "__main__":
    main()
