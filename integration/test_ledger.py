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
