import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis import dashboard, supporting_evidence as evidence


def test_supporting_registry():
    app = FastAPI()
    app.include_router(dashboard.router)
    client = TestClient(app)
    assert client.get("/api/v1/research/supporting-status").json() == dict.fromkeys(evidence.JOBS, True)
    for name in [*evidence.JOBS, "supporting-replays"]:
        resp = client.get("/api/v1/research/reports/" + name)
        assert resp.status_code == 200
        assert resp.content == Path(f"reports/{name}.json").read_bytes()
    primary = {p.name.removesuffix(".lineage.json") for p in Path("reports").glob("*.lineage.json")}
    primary.update(json.loads(Path("reports/recorded-auto-replays.json").read_bytes())["records"])
    assert primary.isdisjoint(evidence.JOBS)


@pytest.mark.parametrize("key", ["parents", "source_sha256", "report_sha256", "rebuilt_sha256", "command"])
def test_stale_refit_invalidates_subgroup_only_within_branch(tmp_path, monkeypatch, key):
    data = json.loads(evidence.INDEX.read_bytes())
    data["records"]["uci350-refit-stability"][key] = "stale"
    target = tmp_path / "bad.json"
    target.write_text(json.dumps(data))
    monkeypatch.setattr(evidence, "INDEX", target)
    assert evidence.status() == {"uci350-group-ablation": True, "uci350-refit-stability": False,
                                "uci350-subgroup-stability": False, "sba-intervention-2022": True}


def test_missing_inventory(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "INDEX", tmp_path / "absent")
    assert not any(evidence.status().values())
