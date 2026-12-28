"""The concentration page serves one published report and adds no data of its own."""
import hashlib
from pathlib import Path
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from aegis.dashboard import WEB, router

REPORT = Path("reports/portfolio-concentration.json")
URL = "/api/v1/research/reports/portfolio-concentration"


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_report_is_served_byte_for_byte(client):
    response = client.get(URL)
    assert response.status_code == 200
    assert response.content == REPORT.read_bytes()


def test_missing_report_is_unavailable(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert client.get(URL).status_code == 503


def test_page_route(client):
    response = client.get("/dashboard/concentration")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert "<h1>Auto Concentration</h1>" in response.text


def test_page_pins_the_published_report_and_reads_no_other_source():
    script = (WEB / "concentration.js").read_text(encoding="utf-8")
    assert re.findall(r'"([0-9a-f]{64})"', script) == [hashlib.sha256(REPORT.read_bytes()).hexdigest()]
    assert re.findall(r"/api/[^\"'`\s]*", script) == [URL]
    assert script.count("fetch(") == 1


def test_page_covers_no_credit_risk_measure():
    page = (WEB / "concentration.html").read_text(encoding="utf-8") + (WEB / "concentration.js").read_text(encoding="utf-8")
    assert not re.search(r"delinquen|charge-?off|credit score|vehicle value|\b(ECL|LGD|EAD|PD)\b", page, re.IGNORECASE)


def test_only_the_model_year_section_has_a_notice_for_a_withheld_table():
    page = (WEB / "concentration.html").read_text(encoding="utf-8")
    sections = page.split("<section ")
    noted = [section for section in sections if 'class="withheld" hidden' in section]
    assert len(noted) == 1 and 'id="model_year-title"' in noted[0]
    assert "at least 50" in noted[0].split('class="withheld" hidden')[1].split("</p>")[0]
