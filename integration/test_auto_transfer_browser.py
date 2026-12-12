import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def test_transfer_by_trust(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-transfer")
    panel.locator("summary").click()
    report = json.loads(Path("reports/auto-transfer.json").read_bytes())
    for trust in report["rows_by_trust"]:
        panel.locator("select").select_option(trust)
        rows = panel.locator("table").first.locator("tbody tr")
        expect(rows).to_have_count(3)
        expect(panel.locator(".interval-row")).to_have_count(3)
        for i, row in enumerate(r for r in report["evaluations"] if r["pool"] == trust):
            expect(rows.nth(i).locator("td").nth(5)).to_have_text(f"{row['boosting']['expected_caught']:.2f}")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_reject_future_labels(page):
    d = json.loads(Path("reports/auto-transfer.json").read_bytes())
    d["training"]["labels_filed_by"] = d["evaluations"][0]["scored_after"]
    page.route("**/reports/auto-transfer", lambda route: route.fulfill(json=d))
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-transfer")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("inconsistent")
    expect(panel.locator("table")).to_have_count(0)
