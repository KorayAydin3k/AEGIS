from playwright.sync_api import expect
from test_browser import workspace, page


def test_focus_scale_and_table_scroll(page):
    page.set_viewport_size({"width": 390, "height": 930})
    page.goto(page.url + "/governance")
    control = page.locator("#audit-scale")
    control.press("Enter")
    expect(control).to_have_attribute("aria-pressed", "true")
    note = page.locator(".audit-scale-controls small")
    expect(note).to_contain_text("Axis")
    rect, label = control.bounding_box(), note.bounding_box()
    assert rect["height"] >= 44 and label["y"] >= rect["y"] + rect["height"] + 4
    region = page.locator("#audit-data .scroll").filter(has=page.locator("#audit-rows"))
    expect(region).to_have_count(1)
    page.wait_for_function("""() => {
      const el = document.querySelector('#audit-rows').closest('.scroll');
      return el.hasAttribute('data-more-columns') && el.tabIndex === 0;
    }""")
    assert "Scroll horizontally" in region.evaluate("e => getComputedStyle(e, '::before').content")
    region.focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_function("() => document.querySelector('#audit-rows').closest('.scroll').scrollLeft > 0")
    page.set_viewport_size({"width": 1440, "height": 930})
    page.wait_for_function("""() => {
      const el = document.querySelector('#audit-rows').closest('.scroll');
      return el.clientWidth >= el.scrollWidth - 1 && !el.hasAttribute('data-more-columns');
    }""")


def test_calibration_notice_and_responsive_tables(page):
    page.goto(page.url + "/validation#calibrationPanel")
    page.select_option("#calibrationModel", "xgboost")
    page.locator("#calibrationRows button").last.press("Enter")
    notice = page.locator("#reliability .single-bin-note")
    expect(notice).to_be_visible()
    assert notice.evaluate("e => getComputedStyle(e).color !== getComputedStyle(e.parentElement).color")
    for width in (390, 768, 1024, 1280, 1440):
        page.set_viewport_size({"width": width, "height": 930})
        page.wait_for_function("""() => {
          const el = document.querySelector('#calibrationRows').closest('.scroll');
          return el.clientWidth > 0 && el.hasAttribute('data-more-columns') ===
            (el.scrollWidth > el.clientWidth + 1);
        }""")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
