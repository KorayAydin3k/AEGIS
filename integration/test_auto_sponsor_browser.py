import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def report():
    return json.loads(Path("reports/auto-sponsor.json").read_bytes())


def open_panel(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-sponsor")
    panel.locator("summary").first.click()
    return panel


def test_sponsor_metrics(page):
    panel = open_panel(page)
    for name, pool in report()["pools"].items():
        panel.get_by_label("Evaluation trust").select_option(name)
        for key in ("log_loss", "brier"):
            panel.get_by_label("Measure").select_option(key)
            expect(panel.locator("table").first.locator("tbody tr")).to_have_count(5)
            rows = panel.locator("table").nth(1).locator("tbody tr")
            for i, r in enumerate(pool["evaluations"]):
                for j, model in enumerate(("raw", "exeter", "local")):
                    expect(rows.nth(i).locator("td").nth(j)).to_have_text(f"{r[model][key]:.6f}")
    panel.get_by_text("Fit and uncertainty", exact=True).click()
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_sponsor_rejects_unverified_queue(page):
    d = report()
    d["pools"]["Bridgecrest 2025-1"]["evaluations"][1]["queue_verified"] = False
    page.route("**/reports/auto-sponsor", lambda route: route.fulfill(json=d))
    panel = open_panel(page)
    expect(panel).to_contain_text("Sponsor evidence unavailable")
    expect(panel.locator("table")).to_have_count(0)
