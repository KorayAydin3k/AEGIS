"""Run against an explicitly configured PostgreSQL instance in an isolated schema."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from aegis import ledger
from aegis.api import EXAMPLE, app
from aegis.outcomes import FinalOutcome, SavedPrediction, reconcile


@pytest.fixture
def client(monkeypatch):
    dsn = os.environ["AEGIS_TEST_LEDGER_DSN"]
    schema = "ledger_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            monkeypatch.setenv("AEGIS_LEDGER_DSN", make_conninfo(dsn, options=f"-c search_path={schema}"))
            with ledger.connect() as db:
                db.execute(ledger.DDL)
                db.execute(ledger.DDL)
            with TestClient(app) as session:
                yield session
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_record_replay_and_reconcile(client):
    path = "/api/v1/risk/predict-recorded"
    payload = {"prediction_id": str(uuid4()), "score_month": "2005-09", "account": EXAMPLE}
    with ThreadPoolExecutor(max_workers=3) as workers:
        responses = list(workers.map(lambda _: client.post(path, json=payload), range(3)))
    assert all(response.status_code == 200 for response in responses)
    first = responses[0].json()
    assert all(response.json() == first for response in responses)
    online = client.post("/api/v1/risk/predict", json=EXAMPLE).json()
    assert all(first[k] == v for k, v in online.items())
    for changed in ({"score_month": "2005-08"}, {"account": EXAMPLE | {"PAY_0": 0}}):
        assert client.post(path, json=payload | changed).status_code == 409
    with ledger.connect() as db:
        records = [SavedPrediction.model_validate(row) for row in ledger.export(db)]
    assert len(records) == 1
    label = FinalOutcome(prediction_id=payload["prediction_id"], outcome_month="2005-10", event=1)
    cohort, = reconcile(records, [label], "2005-10", first["review_threshold"])["cohorts"]
    assert cohort["status"] == "complete"
    assert cohort["metrics"]["mean_prediction"] == first["default_probability"]


def test_monthly_evaluation_cli(client, tmp_path):
    import json
    import subprocess
    import sys

    def record_month(month):
        key = str(uuid4())
        response = client.post("/api/v1/risk/predict-recorded", json={
            "prediction_id": key, "score_month": month, "account": EXAMPLE})
        assert response.status_code == 200
        return key

    first, second = (record_month("2024-12") for _ in range(2))
    other = record_month("2025-01")
    path = tmp_path / "labels.jsonl"
    command = [sys.executable, "-m", "aegis.ledger", "evaluate",
               "--score-month", "2024-12", "--outcomes", str(path)]
    def label(key, event):
        return json.dumps({"prediction_id": key, "outcome_month": "2025-01", "event": event}) + "\n"

    path.write_text("")
    before_close = command + ["--closed-through", "2024-12"]
    report = json.loads(subprocess.check_output(before_close, text=True))
    assert report["closed_through"] == "2024-12"
    cohort, = report["cohorts"]
    assert cohort["status"] == "awaiting_horizon" and cohort["metrics"] is None
    assert (cohort["matched_final_outcomes"], cohort["predictions"]) == (0, 2)
    path.write_text(label(first, 1))
    early = subprocess.run(before_close, text=True, capture_output=True)
    assert early.returncode != 0 and "outside" in early.stderr and not early.stdout

    for contents, count in [("", 0), (label(first, 1), 1), (label(first, 1) + label(second, 0), 2)]:
        path.write_text(contents)
        report = json.loads(subprocess.check_output(command, text=True))
        cohort, = report["cohorts"]
        assert (cohort["score_month"], cohort["outcome_month"]) == ("2024-12", "2025-01")
        assert (cohort["matched_final_outcomes"], cohort["predictions"]) == (count, 2)
        if count < 2:
            assert cohort["status"] == "incomplete" and cohort["metrics"] is None
        else:
            assert cohort["status"] == "complete" and cohort["metrics"]["events"] == 1

    path.write_text(label(other, 0))
    rejected = subprocess.run(command, text=True, capture_output=True)
    assert rejected.returncode != 0 and "Unmatched" in rejected.stderr and not rejected.stdout
