from playwright.sync_api import expect
from test_browser import workspace, page


def test_audit_focus_preserves_data(page):
    page.goto(page.url + "/governance")
    control = page.locator("#audit-scale")
    expect(control).to_be_visible()
    page.select_option("#audit-measure", "selection")
    axis = page.locator("#audit-plot .audit-axis span")
    expect(axis.last).to_have_text("100%")
    snapshot = page.locator("#audit-rows").inner_text()
    point = page.locator("#audit-plot .audit-track span").first
    normal = point.evaluate("el => parseFloat(el.style.left)")
    control.press("Enter")
    expect(control).to_have_attribute("aria-pressed", "true")
    expect(axis.last).to_have_text("20%")
    assert abs(point.evaluate("el => parseFloat(el.style.left)") - 5 * normal) < .01
    assert page.locator("#audit-rows").inner_text() == snapshot
    for key in ("share_of_queue", "false_negative", "false_positive"):
        page.select_option("#audit-measure", key)
        assert page.locator("#audit-plot .audit-track i").evaluate_all(
            "bars => bars.length && bars.every(b => parseFloat(b.style.left) + parseFloat(b.style.width) <= 100.01)"
        )
    control.click()
    expect(axis.last).to_have_text("100%")


def test_single_account_bin(page):
    page.goto(page.url + "/validation#calibrationPanel")
    page.select_option("#calibrationModel", "xgboost")
    buttons = page.locator("#calibrationRows button")
    expect(buttons.last).to_contain_text("n=1")
    buttons.last.press("Enter")
    note = page.locator("#reliability .single-bin-note")
    expect(note).to_be_visible()
    buttons.first.click()
    expect(note).to_have_count(0)


def test_capture_axis_and_comparator(page):
    page.goto(page.url + "/benchmarks?study=auto&experiment=auto-exeter")
    panel = page.locator("#auto-exeter")
    axis = panel.locator(".pair-axis")
    expect(axis).to_be_visible()
    for model in ("logistic", "boosting"):
        panel.get_by_label("Compare against").select_option(model)
        expect(panel.locator(".pair-direction")).to_contain_text(model.capitalize())
        ticks = axis.locator("small").all_text_contents()
        assert ticks[1] == "0" and ticks[0] == "−" + ticks[2].removeprefix("+")
        expect(panel.locator(".interval-row")).to_have_count(3)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert axis.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
