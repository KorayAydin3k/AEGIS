"""The auto portfolio page serves one published report and adds no data of its own."""
import hashlib
from pathlib import Path
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from aegis.dashboard import WEB, router

REPORT = Path("reports/portfolio-auto.json")
URL = "/api/v1/research/reports/portfolio-auto"


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_report_is_served_byte_for_byte(client):
    response = client.get(URL)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.content == REPORT.read_bytes()


def test_unknown_report_is_not_found(client):
    assert client.get("/api/v1/research/reports/portfolio-unknown").status_code == 404


def test_missing_report_is_unavailable(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert client.get(URL).status_code == 503


def test_page_route(client):
    response = client.get("/dashboard/portfolio")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert "<h1>Auto Portfolio Risk</h1>" in response.text


def test_page_pins_the_published_report():
    script = (WEB / "portfolio.js").read_text(encoding="utf-8")
    assert re.findall(r'"([0-9a-f]{64})"', script) == [hashlib.sha256(REPORT.read_bytes()).hexdigest()]


def test_page_reads_no_other_source():
    script = (WEB / "portfolio.js").read_text(encoding="utf-8")
    assert re.findall(r"/api/[^\"'`\s]*", script) == [URL]
    assert script.count("fetch(") == 1
