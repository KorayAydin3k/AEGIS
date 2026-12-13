import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def report():
    return json.loads(Path("reports/auto-monotone.json").read_bytes())


def test_monotone_filters(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-monotone")
    panel.locator("summary").click()
    for group in ("strict", "sensitivity", "reference"):
        panel.get_by_label("Evaluation sample").select_option(group)
        for base in ("logistic", "boosting"):
            panel.get_by_label("Compare against").select_option(base)
            rows = panel.locator("table").first.locator("tbody tr")
            expect(rows).to_have_count(3)
            expect(panel.locator(".interval-row")).to_have_count(3)
            for i, r in enumerate(v for v in report()["evaluations"] if v["group"] == group):
                cells = rows.nth(i).locator("td")
                expect(cells.nth(4)).to_have_text(f"{r['monotone']['expected_caught']:.2f}")
                expect(cells.nth(5)).to_have_text(f"{r['vs_' + base]['delta']:+.2f}")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_challenger_rejects_unequal_capacity(page):
    data = report()
    data["evaluations"][0]["monotone"]["review_slots"] += 1
    page.route("**/reports/auto-monotone", lambda route: route.fulfill(json=data))
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#auto-monotone")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("inconsistent")
    expect(panel.locator("table")).to_have_count(0)
