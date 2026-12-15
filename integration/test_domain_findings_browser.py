from playwright.sync_api import expect
from test_browser import workspace, page


def test_published_findings_by_study(page):
    nav = page.locator(".command .domains")
    expected = {
        "taiwan": "414 defaults captured",
        "sba": "+27 cases vs logistic",
        "german": "67 bad credits in top 100",
        "auto": "Lower log loss in 3/3 months",
    }
    for key, text in expected.items():
        card = nav.locator(f'a[href$="?study={key}"] .study-finding')
        expect(card).to_contain_text(text, timeout=15000)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 960})
        assert nav.locator(".study-finding").evaluate_all(
            """items => items.length === 4 && items.every(el => {
              const box = el.getBoundingClientRect();
              const card = el.closest("a").getBoundingClientRect();
              return box.width > 0 && box.height > 0 && box.bottom <= card.bottom + 1 &&
                box.left >= 0 && box.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1;
            })"""
        )


def test_findings_isolate_missing_evidence(page):
    page.route("**/reports/auto-confirmation", lambda route: route.fulfill(status=503))
    page.route("**/reports/south-german-credit", lambda route: route.fulfill(json={"bad": None}))
    page.reload()
    nav = page.locator(".command .domains")
    expect(nav.get_by_text("Summary unavailable", exact=False)).to_have_count(2)
    expect(nav).to_contain_text("+27 cases vs logistic")
    expect(nav).to_contain_text("414 defaults captured")
    expect(nav.locator("a")).to_have_count(4)
