"""Evaluate a supplied monthly snapshot using the frozen account model."""
import argparse
from calendar import monthrange
from datetime import date
import json
from pathlib import Path
from typing import Annotated

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .api import Account, MODEL_ID, load_serving_model
from .outcomes import FinalOutcome, SavedPrediction, reconcile
from .temporal_intake import checked_rows, parse_day, summarize_timing


BATCH_SIZE = 1024


class Observation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    account_key: str
    score_date: str
    account: Account
    event: Annotated[int, Field(ge=0, le=1)] | None


def replay(metadata: Path, observations: Path, as_of: date, source: str, *,
           synthetic: bool = False) -> dict:
    if as_of.day != monthrange(as_of.year, as_of.month)[1] or not source.strip():
        raise ValueError("Supply a month-end cutoff and a source description")
    unmatched = dict(checked_rows(metadata, as_of))
    timing_summary = summarize_timing(unmatched.items(), as_of)
    timing_summary["sample"] = "synthetic" if synthetic else "unverified"
    inputs, scores, months, labels = [], [], [], []
    model = None

    def score_batch():
        nonlocal model
        if model is None:
            model = load_serving_model()
        scores.extend(model.pipeline.predict_proba(np.concatenate(inputs))[:, 1])
        inputs.clear()

    with observations.open(encoding="utf-8") as stream:
        for line, raw in enumerate(stream, 1):
            if not raw.strip():
                continue
            try:
                row = Observation.model_validate_json(raw)
            except ValidationError:
                raise ValueError(f"Observation line {line}: invalid account or outcome") from None
            timing = unmatched.pop((row.account_key.strip(), row.score_date), None)
            if timing is None or timing[1] != (row.event is not None):
                raise ValueError(f"Observation line {line}: unmatched, duplicated or inconsistent with finalization")
            if row.event is not None:
                labels.append(FinalOutcome(prediction_id=str(len(months)), outcome_month=timing[0], event=row.event))
            inputs.append(row.account.row())
            months.append(row.score_date[:7])
            if len(inputs) == BATCH_SIZE:
                score_batch()
    if unmatched:
        raise ValueError("Timing manifest contains accounts missing from the observations")
    if inputs:
        score_batch()
    predictions = (SavedPrediction(prediction_id=str(i), model_id=MODEL_ID, score_month=month,
                                   default_probability=float(score))
                   for i, (month, score) in enumerate(zip(months, scores, strict=True)))
    report = reconcile(predictions, labels, as_of.isoformat()[:7], model.threshold)
    report["source"] = source
    report["timing_audit"] = timing_summary
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("observations", type=Path)
    parser.add_argument("--as-of", required=True, type=parse_day)
    parser.add_argument("--source", required=True)
    parser.add_argument("--synthetic", action="store_true", help="Mark a demonstration cohort explicitly")
    args = parser.parse_args()
    try:
        result = replay(args.metadata, args.observations, args.as_of, args.source, synthetic=args.synthetic)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Cohort replay failed: {error}\n")
