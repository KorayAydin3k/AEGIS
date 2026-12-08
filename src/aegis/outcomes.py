"""Monitor saved one-month predictions after their outcomes mature."""
import argparse
import json
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError
from sklearn.metrics import brier_score_loss, log_loss

from .api import MODEL_ID, load_serving_model
from .audit import atomic_write
from .baseline import load_groups, summarize
from .calibration import reliability
from .holdout import POLICY_SHA256, read_policy

Month = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]
Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class SavedPrediction(Record):
    prediction_id: Key
    model_id: Literal["uci350-xgb-raw-v1"]
    score_month: Month
    cohort_id: Key
    default_probability: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]

class FinalOutcome(Record):
    prediction_id: Key
    outcome_month: Month
    event: Annotated[int, Field(ge=0, le=1)]

def next_month(month: str) -> str:
    year, number = map(int, month.split("-"))
    return f"{year + number // 12:04d}-{number % 12 + 1:02d}"

def read_records[T: Record](path: Path, schema: type[T]) -> Iterable[T]:
    with path.open(encoding="utf-8") as stream:
        for line, content in enumerate(stream, 1):
            if content.strip():
                try:
                    yield schema.model_validate_json(content)
                except ValidationError as error:
                    raise ValueError(f"{path.name} line {line} fails the {schema.__name__} schema") from error

def cohort_metrics(y: np.ndarray, scores: np.ndarray, threshold: float) -> dict:
    if np.unique(y).size == 2:
        metrics = summarize(y, scores, include_capacity=False)
    else:
        metrics = {"roc_auc": None, "average_precision": None, "mean_prediction": float(scores.mean()),
                   "observed_fraction": float(y.mean()), "brier_score": float(brier_score_loss(y, scores)),
                   "log_loss": float(log_loss(y, scores, labels=[0, 1]))}
    flagged = scores >= threshold
    events = int(y.sum())
    captured = int(y[flagged].sum())
    return {**metrics, "ece_10_fixed_bins": reliability(y, scores)["ece_10_fixed_bins"],
            "events": events, "reviewed": int(flagged.sum()), "captured": captured,
            "recall": captured / events if events else None}

def reconcile(predictions: Iterable[SavedPrediction], outcomes: Iterable[FinalOutcome],
              closed_through: str, threshold: float) -> dict:
    cutoff = TypeAdapter(Month).validate_python(closed_through)
    by_id = {}
    cohorts = defaultdict(list)
    cohort_of = {}
    for prediction in predictions:
        key = prediction.prediction_id
        if key in by_id or prediction.score_month > cutoff:
            raise ValueError("Duplicate prediction ID or score dated after the snapshot")
        by_id[key] = prediction
        month = prediction.score_month
        if cohort_of.setdefault(month, prediction.cohort_id) != prediction.cohort_id:
            raise ValueError("Score month mixes cohort identifiers")
        cohorts[month].append(key)
    if not by_id:
        raise ValueError("Expected at least one saved prediction")
    labels = {}
    for outcome in outcomes:
        key = outcome.prediction_id
        if key not in by_id or key in labels:
            raise ValueError("Unmatched or duplicate outcome ID")
        if outcome.outcome_month != next_month(by_id[key].score_month) or outcome.outcome_month > cutoff:
            raise ValueError("Outcome outside the prediction horizon or snapshot")
        labels[key] = outcome.event

    rows = []
    for month, keys in sorted(cohorts.items()):
        matched = sum(k in labels for k in keys)
        horizon = next_month(month)
        status = "awaiting_horizon" if horizon > cutoff else "incomplete"
        metrics = None
        if horizon <= cutoff and matched == len(keys):
            status = "complete"
            y = np.array([labels[k] for k in keys])
            scores = np.array([by_id[k].default_probability for k in keys])
            metrics = cohort_metrics(y, scores, threshold)
        rows.append({"score_month": month, "outcome_month": horizon, "status": status,
                      "predictions": len(keys), "matched_final_outcomes": matched, "metrics": metrics,
                      "cohort_id": cohort_of[month]})
    return {"model_id": MODEL_ID, "closed_through": cutoff, "policy_sha256": POLICY_SHA256,
            "threshold": threshold, "cohorts": rows}

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--outcomes", type=Path)
    parser.add_argument("--closed-through", help="Last fully closed month (YYYY-MM)")
    args = parser.parse_args()
    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    threshold = policy["results"]["threshold"]
    options = (args.predictions, args.outcomes, args.closed_through)
    if any(options):
        if not all(options):
            parser.error("Supply --predictions, --outcomes and --closed-through together")
        result = reconcile(read_records(args.predictions, SavedPrediction), read_records(args.outcomes, FinalOutcome),
                           args.closed_through, threshold)
        print(json.dumps(result, indent=2, allow_nan=False))
        return

    _, groups = load_groups(("test",))
    x, y = groups["test"]
    model = load_serving_model()
    scores = model.pipeline.predict_proba(x)[:, 1].astype(float)
    # Replay-only row keys link the two exports without exposing borrower identifiers.
    predictions = (SavedPrediction(prediction_id=str(i), model_id=MODEL_ID, score_month="2005-09",
                                   cohort_id="uci350-2005",
                                   default_probability=p) for i, p in enumerate(scores))
    outcomes = (FinalOutcome(prediction_id=str(i), outcome_month="2005-10", event=int(v)) for i, v in enumerate(y))
    result = reconcile(predictions, outcomes, "2005-10", threshold)
    result["source"] = "Retrospective replay of the published UCI 350 test cohort"
    metrics = result["cohorts"][0]["metrics"]
    if (metrics["log_loss"], metrics["roc_auc"], metrics["captured"], metrics["reviewed"]) != (
            model.metrics.log_loss, model.metrics.roc_auc, model.metrics.captured, model.metrics.reviewed):
        raise ValueError("Replay differs from the published evaluation")
    atomic_write(Path("reports/uci350-outcomes.json"), (json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    print(f"October 2005 replay: {len(y)} matched; ROC-AUC {metrics['roc_auc']:.6f}; "
          f"captured {metrics['captured']}/{metrics['events']}")

if __name__ == "__main__":
    main()