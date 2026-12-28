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


def test_market_month_from_sidebar(page):
    page.get_by_role("link", name="Taiwan card market").click()
    table = page.get_by_role("table", name="Institutions · September 2026")
    expect(table.locator("tbody tr")).to_have_count(33)
    page.get_by_label("Observation month").select_option("2015-02")
    table = page.get_by_role("table", name="Institutions · February 2015")
    expect(table.locator("tbody tr")).to_have_count(1)
    expect(page.get_by_role("status")).to_contain_text("76 rows excluded for this month")
    page.get_by_text("Source and coverage", exact=True).click()
    expect(page.locator("#quality")).to_contain_text("4,920 of 5,027 source rows accepted across 141 observation months")
    expect(page.locator("#quality")).to_contain_text("31 excluded rows could not be assigned")
    page.route("**/api/v1/market/taiwan-cards?*", lambda route: route.fulfill(status=503))
    page.get_by_label("Observation month").select_option("2015-01")
    expect(page.get_by_role("status")).to_contain_text("could not be loaded")
    expect(table).not_to_be_visible()
    page.unroute("**/api/v1/market/taiwan-cards?*")
    page.get_by_role("button", name="Retry").click()
    expect(page.get_by_role("table", name="Institutions · January 2015").locator("tbody tr")).to_have_count(39)


def test_governance_evidence_from_sidebar(page):
    page.get_by_role("link", name="Governance").click()
    expect(page.get_by_role("heading", name="Model card · uci350-xgb-raw-v1")).to_be_visible()
    expect(page.get_by_role("heading", name="Research use", exact=True)).to_be_visible()
    report = json.loads(Path("reports/uci350-demographics.json").read_text())
    rows = page.locator("#audit-rows tr")
    for dimension, groups in report["groups"].items():
        page.get_by_label("Group by").select_option(dimension)
        expect(rows).to_have_count(len(groups))
        for name, group in groups.items():
            row = rows.filter(has=page.get_by_role("rowheader", name=name.replace("_", " "), exact=True))
            selection = group["selection"]
            expect(row.get_by_role("cell").first).to_have_text(
                f"{selection['count']} / {selection['denominator']}"
            )


def test_governance_card_remains_visible_when_audit_unavailable(page):
    page.route("**/api/v1/governance/demographics", lambda route: route.fulfill(status=503))
    page.get_by_role("link", name="Governance").click()
    expect(page.locator("#audit-status")).to_have_text("Published demographic audit unavailable.")
    expect(page.locator("#audit-data")).to_be_hidden()
    expect(page.get_by_role("heading", name="Research use", exact=True)).to_be_visible()


def test_release_navigation_and_layout(workspace):
    """Exercise normal paths without the intentional API errors in negative tests."""
    browser, root = workspace
    paths = ("", "/benchmarks", "/benchmarks?study=taiwan", "/benchmarks?study=sba",
             "/benchmarks?study=german", "/validation", "/governance", "/taiwan-cards", "/scenarios", "/portfolio", "/concentration")
    failures = []
    destinations = set()
    with browser.new_context(reduced_motion="reduce") as context:
        tab = context.new_page()
        tab.on("pageerror", lambda error: failures.append(str(error)))
        tab.on("console", lambda msg: failures.append(msg.text) if msg.type == "error" else None)
        tab.on("requestfailed", lambda req: failures.append((req.url, req.failure)))
        tab.on("response", lambda r: failures.append((r.url, r.status)) if r.status >= 400 else None)
        for path in paths:
            tab.goto(root + path, wait_until="networkidle")
            expect(tab.locator("main")).to_have_count(1)
            expect(tab.locator("nav.rail [aria-current]")).to_have_count(1)
            assert tab.locator("html").get_attribute("lang") == "en"
            assert tab.title().strip()
            ids = tab.locator("[id]").evaluate_all("els => els.map(e => e.id)")
            assert len(ids) == len(set(ids)), path
            destinations.update(tab.locator("nav.rail a").evaluate_all("els => els.map(e => e.href)"))
            for width in (1440, 1280, 1024, 768, 390):
                tab.set_viewport_size({"width": width, "height": 950})
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), (path, width)
        tab.goto(root, wait_until="networkidle")
        for href in destinations:
            target, _, fragment = href.partition("#")
            assert target.split("?")[0] in {root + path for path in paths}, href
            if fragment:
                assert target == root and tab.evaluate("id => !!document.getElementById(id)", fragment), href
    assert not failures, failures


def test_failed_import_preserves_last_valid_portfolio(page):
    def upload(name, body):
        page.set_input_files("#file", {"name": name, "mimeType": "application/json", "buffer": body})

    accounts = page.request.get(page.url.split("/dashboard")[0] + "/api/v1/dashboard/evidence").json()["example_accounts"]
    expect(page.locator("#file")).to_be_enabled()
    upload("sample.json", json.dumps({"accounts": accounts[:1]}).encode())
    expect(page.locator("#source")).to_have_text("Imported portfolio · sample.json")
    expect(page.locator("#localScore")).to_contain_text("59.38%")
    upload("broken.json", b'{"private-marker"')
    expect(page.locator("#error")).to_have_text("Import failed. Check the JSON syntax.")
    upload("missing.json", b'{"accounts":[{}]}')
    expect(page.locator("#error")).to_contain_text("Import failed. body.accounts.0")
    expect(page.locator("#source")).to_have_text("Imported portfolio · sample.json")
    expect(page.locator("#content")).to_be_visible()
    page.select_option("#portfolio", "held")
    page.select_option("#portfolio", "imported")
    expect(page.locator("#localScore")).to_contain_text("59.38%")
    expect(page.locator("#accountIndex")).to_have_attribute("max", "1")


def test_portfolio_switch_supersedes_slow_import(page):
    expect(page.locator("#file")).to_be_enabled()
    page.evaluate("""() => {
      const read = File.prototype.text;
      File.prototype.text = function () {
        return new Promise(resolve => { window.finishRead = () => resolve(read.call(this)) })
      };
    }""")
    page.set_input_files("#file", {"name": "slow.json", "mimeType": "application/json", "buffer": b"invalid"})
    page.select_option("#portfolio", "example")
    page.evaluate("window.finishRead()")
    expect(page.locator("#localScore")).to_contain_text("59.38%")
    expect(page.locator("#error")).to_be_hidden()
