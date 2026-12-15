from playwright.sync_api import expect
from test_browser import workspace, page


def load_base(page):
    page.goto(page.url + "/scenarios")
    page.get_by_role("button", name="Load example for Base").click()


def test_loss_shares_and_keyboard_inspection(page):
    load_base(page)
    page.locator("#evaluate").click()
    drivers = page.locator("#loss-drivers .driver-row")
    expect(drivers).to_have_count(2)
    expect(drivers.first).to_contain_text("74.07%")
    expect(drivers.last).to_contain_text("25.93%")
    rows = page.locator("#results tbody tr")
    expect(rows.first.locator("td").first).to_have_text("2.00%")
    expect(rows.first.locator("td").nth(1)).to_have_text("35.00%")
    drivers.first.press("Enter")
    expect(rows.nth(1)).to_be_focused()
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert drivers.evaluate_all("items => items.every(e => e.scrollWidth <= e.clientWidth + 1)")
    page.get_by_label("Base PD row 1").fill("0")
    page.get_by_label("Base PD row 2").fill("0")
    expect(page.locator("#results")).to_be_hidden()
    page.locator("#evaluate").click()
    expect(page.locator("#loss-drivers")).to_contain_text("Portfolio shares are undefined")
    expect(drivers).to_have_count(0)


def test_loss_driver_stress_sign_and_switch(page):
    load_base(page)
    page.select_option("#mode", "compare")
    page.locator("#copy-base").click()
    page.get_by_label("Stress Scenario ID").fill("scenario-76")
    page.get_by_label("Stress Assumption source").fill("Synthetic sensitivity test")
    page.get_by_label("Stress PD row 1").fill("0.04")
    page.get_by_label("Stress PD row 2").fill("0.04")
    page.locator("#evaluate").click()
    values = page.locator("#loss-drivers .driver-row strong")
    expect(values).to_have_text(["-1,000.00", "+700.00"])
    switch = page.get_by_label("Contribution measure")
    switch.select_option("stress_expected_loss")
    expect(values.first).to_contain_text("58.33%")
    switch.select_option("base_expected_loss")
    expect(values.first).to_contain_text("74.07%")
    switch.select_option("change")
    expect(values).to_have_text(["-1,000.00", "+700.00"])
    expect(page.locator("#results tbody td:last-child")).to_have_text(["700.00", "-1,000.00"])
