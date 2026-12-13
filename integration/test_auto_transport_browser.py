import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def report():
    return json.loads(Path("reports/auto-transport.json").read_bytes())


def test_transport_by_pool_and_metric(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-transport")
    panel.locator("summary").click()
    for pool, data in report()["pools"].items():
        panel.get_by_label("Evaluation trust").select_option(pool)
        for key in ("log_loss", "brier"):
            panel.get_by_label("Measure").select_option(key)
            expect(panel.locator("table").first.locator("tbody tr")).to_have_count(5)
            rows = panel.locator("table").nth(1).locator("tbody tr")
            for i, r in enumerate(data["evaluations"]):
                expect(rows.nth(i).locator("td").nth(1)).to_have_text(f"{r['adjusted'][key]:.6f}")
        if pool == "Bridgecrest 2024-1":
            expect(panel).to_contain_text("supplied training data")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_transport_rejects_hidden_queue_change(page):
    d = report()
    d["pools"]["Bridgecrest 2025-1"]["evaluations"][1]["adjusted"]["expected_caught"] += 1
    page.route("**/reports/auto-transport", lambda route: route.fulfill(json=d))
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-transport")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("inconsistent")
    expect(panel.locator("table")).to_have_count(0)
