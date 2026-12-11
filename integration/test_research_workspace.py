"""Exercise published study evidence and the institution-history drill-down."""
import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page  # shared browser fixtures


def test_study_reports_at_supported_widths(page):
    root = page.url
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 950})
        for study, count in (("taiwan", 6), ("sba", 4), ("german", 1)):
            page.goto(root + "/benchmarks?study=" + study)
            links = page.get_by_role("link", name="Open source report")
            expect(links).to_have_count(count)
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            for link in links.all():
                path = link.get_attribute("href")
                name = path.split("/")[-1]
                if name == "sba-2022":
                    name = "sba-holdout-2022"
                assert page.request.get(root.split("/dashboard")[0] + path).json() == json.loads(Path(f"reports/{name}.json").read_text())


def test_institution_history(page):
    page.get_by_role("link", name="Taiwan card market").click()
    page.get_by_text("Institution history", exact=True).click()
    expect(page.locator("#history-table")).to_be_visible()
    selected = page.locator("#month").input_value()
    assert selected in page.locator("#history-table tbody").inner_text()
