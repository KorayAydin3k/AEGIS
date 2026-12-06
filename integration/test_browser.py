"""Exercise release workflows in Chromium against a real loopback API."""
import json
import os
from pathlib import Path
import socket
from threading import Thread
from time import monotonic, sleep

from playwright.sync_api import expect, sync_playwright
import pytest
import uvicorn


@pytest.fixture(scope="module")
def workspace():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/dashboard"
        server = uvicorn.Server(uvicorn.Config("aegis.api:app", log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 30
            while not server.started:
                if not thread.is_alive() or monotonic() > deadline:
                    pytest.fail("Dashboard API failed to start")
                sleep(0.05)
            with sync_playwright() as engine:
                browser = engine.chromium.launch(executable_path=os.getenv("AEGIS_CHROMIUM_PATH"))
                try:
                    yield browser, url
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(10)


@pytest.fixture
def page(workspace):
    browser, url = workspace
    with browser.new_context() as context:
        tab = context.new_page()
        tab.goto(url)
        yield tab


def test_validation_from_sidebar(page):
    page.get_by_role("link", name="Model validation").click()
    expect(page.locator("nav.rail a[aria-current=page]")).to_have_text("Model validation")
    expect(page.locator("html")).to_have_css("color-scheme", "dark")
    expect(page.locator("#segments")).to_contain_text("836 missed")
    page.get_by_text("Segment counts and probability calibration", exact=True).click()
    expect(page.locator("#segmentRows tr")).to_have_count(2)


def test_selected_account_report(page):
    page.select_option("#portfolio", "example")
    for number, score in [(1, "59.38%"), (2, "14.94%")]:
        page.locator("#accountIndex").fill(str(number))
        expect(page.locator("#localScore")).to_contain_text(score)
        with page.expect_download() as pending:
            page.get_by_role("button", name="Download account report").click()
        download = pending.value
        assert download.suggested_filename == f"AEGIS-account-{number}-report.html"
        assert score in download.path().read_text()


def test_monthly_coverage_replaces_previous_metrics(page):
    page.get_by_role("link", name="Monthly outcomes").click()
    fixture = Path("reports/uci350-outcomes.json")
    upload = page.locator("#monthly-file")
    upload.set_input_files(fixture)
    expect(page.locator("#monthly-coverage")).to_contain_text("6,000 / 6,000")
    expect(page.locator("#monthly-metrics")).to_contain_text("0.7753")

    report = json.loads(fixture.read_text())
    report["source"] = "Synthetic incomplete import fixture"
    report["cohorts"][0].update(status="incomplete", predictions=2, matched_final_outcomes=1, metrics=None)
    upload.set_input_files({"name": "partial.json", "mimeType": "application/json",
                            "buffer": json.dumps(report).encode()})
    expect(page.locator("#monthly-coverage")).to_contain_text("1 / 2")
    expect(page.locator("#monthly-metrics")).to_be_empty()
    expect(page.locator("#monthly-note")).to_contain_text("Final outcomes are missing")
