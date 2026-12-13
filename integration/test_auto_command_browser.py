from playwright.sync_api import expect
from test_browser import workspace, page


def test_command_domains_and_separate_market(page):
    domains = page.get_by_role("navigation", name="Research domains")
    paths = domains.locator("a").evaluate_all("links => links.map(a => a.getAttribute('href'))")
    assert paths == ["/dashboard/benchmarks?study=" + key for key in ("taiwan", "sba", "german", "auto")]
    market = page.locator(".command .market-brief")
    expect(market).to_have_attribute("href", "/dashboard/taiwan-cards")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        expect(market).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert domains.locator("a").evaluate_all("links => links.every(a => a.scrollWidth <= a.clientWidth)")
        assert market.bounding_box()["y"] >= domains.bounding_box()["y"] + domains.bounding_box()["height"]
    market.click()
    expect(page.locator("#month")).to_be_visible()


def test_auto_from_command_keyboard(page):
    auto = page.locator(".domains").get_by_role("link", name="Auto Credit Research")
    auto.focus()
    page.keyboard.press("Enter")
    expect(page.locator('.study-switch [aria-current="page"]')).to_have_text("Auto Credit Research")
    expect(page.locator("#auto-confirmation table").first).to_be_visible()
    page.go_back()
    expect(page.locator("#taiwan-portfolio")).to_be_visible()
