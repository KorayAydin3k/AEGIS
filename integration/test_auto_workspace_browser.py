from playwright.sync_api import expect
from test_browser import workspace, page


def test_auto_research_navigation(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(page.url + "/benchmarks")
    page.locator(".study-switch").get_by_text("Auto Credit Research").click()
    menu = page.get_by_role("navigation", name="Auto loan experiments")
    links = menu.get_by_role("link")
    expect(links).to_have_count(12)
    for i in range(12):
        target = links.nth(i)
        slug = target.get_attribute("href").split("=")[-1]
        target.click()
        expect(links.nth(i)).to_have_attribute("aria-current", "page")
        expect(page.locator(".auto-workspace article")).to_have_count(1)
        expect(page.locator("#" + slug + " table").first).to_be_visible()
    assert not errors


def test_auto_mobile_and_invalid_route(page):
    page.goto(page.url + "/benchmarks?study=auto&experiment=unknown")
    expect(page.locator(".auto-workspace")).to_contain_text("Unknown auto loan experiment")
    page.set_viewport_size({"width": 390, "height": 900})
    page.get_by_label("Select auto experiment").select_option(label="Santander 2024-3")
    expect(page.locator("#auto-confirmation table").first).to_be_visible()
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("Control+k")
    page.get_by_role("searchbox", name="Find a view").fill("auto credit")
    expect(page.locator("#view-finder nav a")).to_have_count(1)
