import hashlib
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from aegis.review_cost import ReviewCost, evaluate_queues
from aegis.scenario_api import router

app = FastAPI()
app.include_router(router)
client = TestClient(app)
URL = "/api/v1/scenarios/sba-2022-review"
CAPACITY = Path("reports/sba-capacity-2022.json")
REQUEST = dict(cost_cents=1000, benefit_cents=20000, capacity_sha256=hashlib.sha256(CAPACITY.read_bytes()).hexdigest())


def test_net_and_increment():
    response = client.post(URL, json=REQUEST)
    assert response.status_code == 200
    rows = response.json()["rows"]
    assert rows[1]["cost_cents"] == 4529000
    assert rows[1]["boosting"]["net_cents"] == 2331000
    assert rows[1]["gap_cents"] == 540000
    assert rows[-1]["boosting"]["increment_cents"] == 67 * 20000 - 2264 * 1000
    for name in ("logistic", "boosting"):
        assert sum(row[name]["increment_cents"] for row in rows) == rows[-1][name]["net_cents"]


@pytest.mark.parametrize("cost", [-1, 0.1, True, "1", 10**10 + 1])
def test_invalid_cents(cost):
    assert client.post(URL, json=dict(REQUEST, cost_cents=cost)).status_code == 422


def test_zero_benefit_and_stale_digest():
    result = client.post(URL, json=dict(REQUEST, benefit_cents=0)).json()["rows"][0]
    assert result["gap_cents"] == 0
    assert result["boosting"]["net_cents"] == -result["cost_cents"]
    assert client.post(URL, json=dict(REQUEST, capacity_sha256="0" * 64)).status_code == 503


def test_reference_mismatch(tmp_path):
    parent = Path("reports/sba-holdout-2022.json")
    (tmp_path / parent.name).write_bytes(parent.read_bytes())
    data = json.loads(CAPACITY.read_bytes())
    data["capacities"][1]["boosting_caught"] += 1
    raw = json.dumps(data).encode()
    (tmp_path / CAPACITY.name).write_bytes(raw)
    with pytest.raises(ValueError, match="Reference queue"):
        evaluate_queues(ReviewCost(**dict(REQUEST, capacity_sha256=hashlib.sha256(raw).hexdigest())), tmp_path)
