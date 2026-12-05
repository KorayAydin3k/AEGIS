"""PostgreSQL persistence for opt-in recorded predictions."""
import argparse
import json
import os
from collections.abc import Iterator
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "export"))
    args = parser.parse_args()
    with connect() as db:
        if args.action == "init":
            db.execute(DDL)
        else:
            for item in export(db):
                print(json.dumps(item))


if __name__ == "__main__":
    main()
