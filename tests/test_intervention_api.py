import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis.intervention import CAPACITY_SHA
from aegis.scenario_api import router

app = FastAPI()
app.include_router(router)
client = TestClient(app)
URL = "/api/v1/scenarios/sba-2022-intervention"
BASE = dict(capacity_sha256=CAPACITY_SHA, cost_cents=5000, avoided_cents=1000000, success_bps=1000)


def test_published_and_counterfactual():
    assert client.post(URL, json=BASE).json() == json.loads(Path("reports/sba-intervention-2022.json").read_bytes())
    result = client.post(URL, json=dict(BASE, success_bps=900)).json()
    assert result["rows"][2]["boosting"]["marginal"]["net_cents"] == -880000
    zero = client.post(URL, json=dict(BASE, avoided_cents=0)).json()
    assert zero["rows"][2]["logistic"]["total"]["break_even_bps"] is None


@pytest.mark.parametrize("change", [dict(success_bps=True), dict(success_bps=10001),
                                    dict(cost_cents=-1), dict(avoided_cents=0.5), dict(extra=0)])
def test_strict_intervention(change):
    assert client.post(URL, json={**BASE, **change}).status_code == 422


def test_stale_intervention():
    assert client.post(URL, json=dict(BASE, capacity_sha256="0" * 64)).status_code == 409
