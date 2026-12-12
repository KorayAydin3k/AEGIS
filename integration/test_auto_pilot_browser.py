from playwright.sync_api import expect
from test_browser import workspace, page


def test_pilot_coverage(page):
    page.goto(page.url + "/benchmarks")
    pilot = page.locator("#auto-pilot")
    pilot.locator("summary").click()
    expect(pilot.locator("table")).to_have_count(2)
    expect(pilot).to_contain_text("13,255")
    expect(pilot).to_contain_text("99.17")
    expect(pilot.locator("table").last.locator("tbody tr")).to_have_count(6)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 940})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_pilot_unavailable(page):
    page.route("**/reports/bridgecrest-2024-1-pilot", lambda route: route.fulfill(status=503))
    page.goto(page.url + "/benchmarks")
    pilot = page.locator("#auto-pilot")
    pilot.locator("summary").click()
    expect(pilot.get_by_role("status")).to_contain_text("unavailable")
    expect(pilot.locator("table")).to_have_count(0)
