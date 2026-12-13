import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def report():
    return json.loads(Path("reports/auto-external.json").read_bytes())


def test_external_rules(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-external")
    panel.locator("summary").click()
    for mode in ("strict", "sensitivity"):
        panel.locator("select").select_option(mode)
        expect(panel.locator(".interval-row")).to_have_count(3)
        for i, r in enumerate(report()["evaluations"]):
            row = r if mode == "strict" else r["sensitivity"]
            cells = panel.locator("table").first.locator("tbody tr").nth(i).locator("td")
            expect(cells.nth(0)).to_have_text(f"{row['labeled']:,}")
            expect(cells.nth(5)).to_have_text(f"{row['boosting']['expected_caught']:.2f}")
        for width in (1440, 1280, 1024, 768, 390):
            page.set_viewport_size({"width": width, "height": 960})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_inconsistent_external_sample(page):
    data = report()
    data["evaluations"][0]["omitted"] += 1
    page.route("**/reports/auto-external", lambda route: route.fulfill(json=data))
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-external")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("inconsistent")
    expect(panel.locator("table")).to_have_count(0)
