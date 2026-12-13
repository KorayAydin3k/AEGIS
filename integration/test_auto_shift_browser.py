import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def test_shift_filters(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-shift")
    panel.locator("summary").click()
    data = json.loads(Path("reports/auto-shift.json").read_bytes())
    for month, samples in data["months"].items():
        panel.get_by_label("Outcome month").select_option(month)
        for rule in ("strict", "sensitivity"):
            panel.get_by_label("Santander rule").select_option(rule)
            rows = panel.locator("table").first.locator("tbody tr")
            expect(rows).to_have_count(7)
            for i, b in enumerate(samples[rule]["bands"]):
                expect(rows.nth(i).locator("td").first).to_have_text(f"{b['n']:,}")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_shift_mismatch_and_retry(page):
    data = json.loads(Path("reports/auto-shift.json").read_bytes())
    data["months"]["2026-08"]["strict"]["bands"][0]["n"] += 1
    page.route("**/reports/auto-shift", lambda route: route.fulfill(json=data), times=1)
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-shift")
    toggle = panel.locator("summary")
    toggle.click()
    expect(panel.get_by_role("status")).to_contain_text("inconsistent")
    expect(panel.locator("table")).to_have_count(0)
    toggle.click()
    toggle.click()
    expect(panel.locator("table")).to_have_count(2)
