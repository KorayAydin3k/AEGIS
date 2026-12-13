import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def report():
    return json.loads(Path("reports/auto-recalibration.json").read_bytes())


def test_calibration_switch(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-recalibration")
    panel.locator("summary").click()
    for key in ("log_loss", "brier"):
        panel.locator("select").select_option(key)
        rows = panel.locator("table").first.locator("tbody tr")
        expect(rows).to_have_count(3)
        for i, r in enumerate(report()["evaluations"]):
            expect(rows.nth(i).locator("td").nth(1)).to_have_text(f"{r['adjusted'][key]:.6f}")
        expect(panel.get_by_text("Paired 95% interval", exact=True)).to_have_count(int(key == "log_loss"))
        for width in (1440, 1280, 1024, 768, 390):
            page.set_viewport_size({"width": width, "height": 960})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_reject_unverified_queue(page):
    d = report()
    d["evaluations"][0]["queue_verified"] = False
    page.route("**/reports/auto-recalibration", lambda route: route.fulfill(json=d))
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-recalibration")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("inconsistent")
    expect(panel.locator("table")).to_have_count(0)
