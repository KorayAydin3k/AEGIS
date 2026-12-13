import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def open_confirmation(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-confirmation")
    panel.locator("summary").click()
    return panel


def test_confirmation_metrics(page):
    panel = open_confirmation(page)
    expect(panel.get_by_role("status")).to_contain_text("Lower log loss in 3/3 months · Lower Brier score in 2/3")
    expect(panel.locator("tbody tr")).to_have_count(6)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width <= 768:
            assert panel.locator(".table-wrap").evaluate_all("els => els.every(e => e.scrollWidth <= e.clientWidth)")


def test_confirmation_rejects_changed_fit_and_retries(page):
    d = json.loads(Path("reports/auto-confirmation.json").read_bytes())
    d["calibration"]["slope"] += 0.01
    page.route("**/reports/auto-confirmation", lambda route: route.fulfill(json=d), times=1)
    panel = open_confirmation(page)
    expect(panel.get_by_role("status")).to_contain_text("unavailable")
    expect(panel.locator("table")).to_have_count(0)
    panel.locator("summary").click()
    panel.locator("summary").click()
    expect(panel.locator("table")).to_have_count(2)
