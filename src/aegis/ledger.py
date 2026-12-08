"""PostgreSQL persistence for opt-in recorded predictions."""
import argparse
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import HTTPException

from .dashboard import cohort_view

if TYPE_CHECKING:
    import psycopg
    from .api import Prediction


def connect() -> "psycopg.Connection":
    import psycopg
    return psycopg.connect(os.environ["AEGIS_LEDGER_DSN"], connect_timeout=5)


DDL = """
CREATE TABLE IF NOT EXISTS aegis_predictions (
    prediction_id uuid PRIMARY KEY,
    score_month text NOT NULL,
    cohort_id text NOT NULL,
    scored_at timestamptz NOT NULL DEFAULT current_timestamp,
    request_digest text NOT NULL,
    model_id text NOT NULL,
    default_probability double precision NOT NULL CHECK (default_probability BETWEEN 0 AND 1),
    review_threshold double precision NOT NULL CHECK (review_threshold BETWEEN 0 AND 1)
)
"""

ADD_COHORT = "ALTER TABLE aegis_predictions ADD COLUMN IF NOT EXISTS cohort_id text NOT NULL DEFAULT %s"


class ConflictingPrediction(ValueError):
    pass


def record(key: UUID, month: str, digest: str, prediction: "Prediction", cohort_id: str) -> dict:
    with connect() as db:
        db.execute("""
            INSERT INTO aegis_predictions
              (prediction_id, score_month, cohort_id, request_digest, model_id, default_probability, review_threshold)
            VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (prediction_id) DO NOTHING
            """, (key, month, cohort_id, digest, prediction.model_id, prediction.default_probability, prediction.review_threshold))
        saved = db.execute("""
            SELECT request_digest, score_month, cohort_id, model_id, default_probability, review_threshold, scored_at
            FROM aegis_predictions WHERE prediction_id = %s
            """, (key,)).fetchone()
        if saved[:3] != (digest, month, cohort_id):
            raise ConflictingPrediction("Prediction ID already belongs to a different request")
        return dict(prediction_id=str(key), score_month=month, cohort_id=saved[2], scored_at=saved[6], model_id=saved[3],
                    default_probability=saved[4], review_threshold=saved[5], flagged_for_review=saved[4] >= saved[5])


def export(db: "psycopg.Connection") -> Iterator[dict]:
    fields = ("prediction_id", "model_id", "score_month", "cohort_id", "default_probability")
    with db.cursor(name="aegis_prediction_export") as cursor:
        cursor.execute("""
            SELECT prediction_id::text, model_id, score_month, cohort_id, default_probability
            FROM aegis_predictions ORDER BY score_month, prediction_id
        """)
        for row in cursor:
            yield dict(zip(fields, row, strict=True))


def evaluate_month(db: "psycopg.Connection", score_month: str, outcomes: Path,
                   closed_through: str | None = None) -> dict:
    from pydantic import TypeAdapter
    from .holdout import read_policy
    from .outcomes import FinalOutcome, Month, SavedPrediction, next_month, read_records, reconcile

    month = TypeAdapter(Month).validate_python(score_month)
    threshold = read_policy(Path("reports/uci350-operating-point.json").read_bytes())["results"]["threshold"]
    with db.cursor(name="aegis_monthly_evaluation") as cursor:
        cursor.execute("""
            SELECT prediction_id::text, model_id, cohort_id, default_probability, review_threshold
            FROM aegis_predictions WHERE score_month = %s ORDER BY prediction_id
        """, (month,))

        def predictions():
            cohort = None
            for key, model, recorded_cohort, score, recorded_threshold in cursor:
                if recorded_threshold != threshold:
                    raise ValueError("Recorded review threshold differs from the frozen policy")
                if cohort is None:
                    cohort = recorded_cohort
                elif recorded_cohort != cohort:
                    raise ValueError("Recorded predictions mix cohorts in one score month")
                yield SavedPrediction(prediction_id=key, model_id=model, score_month=month,
                                      cohort_id=recorded_cohort, default_probability=score)

        cutoff = next_month(month) if closed_through is None else closed_through
        report = reconcile(predictions(), read_records(outcomes, FinalOutcome), cutoff, threshold)
    report["source"] = "Current PostgreSQL ledger for the selected score month"
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init")
    actions.add_parser("export")
    evaluate = actions.add_parser("evaluate", help="Evaluate one recorded cohort after its outcome month closes")
    evaluate.add_argument("--score-month", required=True, help="Recorded observation month (YYYY-MM)")
    evaluate.add_argument("--outcomes", required=True, type=Path, help="Final outcomes for this cohort (JSONL)")
    evaluate.add_argument("--closed-through", help="Last finalized calendar month (YYYY-MM). Defaults to the outcome month.")
    args = parser.parse_args()
    if not os.environ.get("AEGIS_LEDGER_DSN", "").strip():
        parser.error("Set AEGIS_LEDGER_DSN to the connection string for your PostgreSQL ledger.")
    if args.action == "init":
        try:
            cohort = cohort_view("evidence")
        except HTTPException:
            parser.exit(1, "Cohort registry unavailable\n")
        with connect() as db:
            db.execute(DDL)
            db.execute(ADD_COHORT, (cohort,))
        return
    with connect() as db:
        if args.action == "export":
            for item in export(db):
                print(json.dumps(item))
        else:
            try:
                report = evaluate_month(db, args.score_month, args.outcomes, args.closed_through)
            except (ValueError, OSError) as error:
                parser.exit(1, f"Monthly evaluation failed: {error}\n")
            print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
