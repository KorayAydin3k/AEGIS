"""PostgreSQL persistence for opt-in recorded predictions."""
import argparse
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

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
    scored_at timestamptz NOT NULL DEFAULT current_timestamp,
    request_digest text NOT NULL,
    model_id text NOT NULL,
    default_probability double precision NOT NULL CHECK (default_probability BETWEEN 0 AND 1),
    review_threshold double precision NOT NULL CHECK (review_threshold BETWEEN 0 AND 1)
)
"""


class ConflictingPrediction(ValueError):
    pass


def record(key: UUID, month: str, digest: str, prediction: "Prediction") -> dict:
    with connect() as db:
        db.execute("""
            INSERT INTO aegis_predictions
              (prediction_id, score_month, request_digest, model_id, default_probability, review_threshold)
            VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (prediction_id) DO NOTHING
            """, (key, month, digest, prediction.model_id, prediction.default_probability, prediction.review_threshold))
        saved = db.execute("""
            SELECT request_digest, score_month, model_id, default_probability, review_threshold, scored_at
            FROM aegis_predictions WHERE prediction_id = %s
            """, (key,)).fetchone()
        if saved[:2] != (digest, month):
            raise ConflictingPrediction("Prediction ID already belongs to a different request")
        return dict(prediction_id=str(key), score_month=month, scored_at=saved[5], model_id=saved[2],
                    default_probability=saved[3], review_threshold=saved[4], flagged_for_review=saved[3] >= saved[4])


def export(db: "psycopg.Connection") -> Iterator[dict]:
    fields = ("prediction_id", "model_id", "score_month", "default_probability")
    with db.cursor(name="aegis_prediction_export") as cursor:
        cursor.execute("""
            SELECT prediction_id::text, model_id, score_month, default_probability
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
            SELECT prediction_id::text, model_id, default_probability, review_threshold
            FROM aegis_predictions WHERE score_month = %s ORDER BY prediction_id
        """, (month,))

        def predictions():
            for key, model, score, recorded_threshold in cursor:
                if recorded_threshold != threshold:
                    raise ValueError("Recorded review threshold differs from the frozen policy")
                yield SavedPrediction(prediction_id=key, model_id=model, score_month=month,
                                      default_probability=score)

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
    with connect() as db:
        if args.action == "init":
            db.execute(DDL)
        elif args.action == "export":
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
