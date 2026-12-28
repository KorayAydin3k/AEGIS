"""Check every figure on the auto portfolio page against the published report."""
import json
from pathlib import Path

from playwright.sync_api import expect
import pytest
from test_browser import workspace, page

REPORT = Path("reports/portfolio-auto.json")
DATA = json.loads(REPORT.read_bytes())
ROUTE = "**/api/v1/research/reports/portfolio-auto"
GROUPS = ("0", "1-30", "31-60", "61-90", "91+")
MOVES = ("improved", "same", "one_bucket_worse", "two_or_more_worse", "charged_off", "closed", "not_given")
IMPOSSIBLE = {("0", "improved"), ("61-90", "two_or_more_worse"),
              ("91+", "one_bucket_worse"), ("91+", "two_or_more_worse")}


def share(value, digits=1):
    if value is None:
        return "Not available"
    return value[0].upper() + value[1:] if isinstance(value, str) else f"{value:.{digits}f}%"


def cells(page, table):
    return page.locator(f"{table} tbody tr").evaluate_all(
        "rows => rows.map(row => Array.from(row.cells, cell => cell.textContent.trim()))")


@pytest.fixture
def portfolio(page):
    page.goto(page.url + "/portfolio")
    expect(page.locator("#report")).to_be_visible()
    return page


def test_four_sections_state_observed_data(portfolio):
    errors = []
    portfolio.on("pageerror", lambda error: errors.append(str(error)))
    portfolio.reload()
    sections = portfolio.locator("main section")
    expect(sections.locator("h2")).to_have_text(
        ["Portfolio Overview", "Delinquency Intelligence", "Observed Migration", "Historical Performance"])
    for i in range(4):
        expect(sections.nth(i)).to_be_visible()
        expect(sections.nth(i).locator(".observed")).to_have_text("Observed Data")
    expect(portfolio.locator("#source")).to_contain_text("Bridgecrest 2024-1")
    expect(portfolio.locator("#source")).to_contain_text(DATA["source_manifest_sha256"])
    for note in DATA["notes"]:
        expect(portfolio.locator("#source")).to_contain_text(note)
    assert not errors


def test_overview_matches_all_ten_months(portfolio):
    assert cells(portfolio, "#overview-table") == [[
        row["month"], row["filed"], f"{row['active_balance']:,}", f"{row['active_loans']:,}", f"{row['loans_in_file']:,}",
        f"{row['charged_off']:,}", f"{row['charged_off_loans']:,}", f"{row['recovered']:,}", f"{row['recovered_loans']:,}",
        share(row["charge_off_rate_percent"], 2), share(row["net_loss_rate_percent"], 2),
        f"{row['balance_not_given_rounded']:,}"] for row in DATA["monthly"]]


def test_january_has_no_rate(portfolio):
    slider = portfolio.get_by_label("Inspect overview month")
    expect(portfolio.locator("#kpi-month")).to_have_text("October 2026")
    expect(portfolio.locator("#kpis")).to_contain_text("2.74%")
    slider.press("Home")
    expect(portfolio.locator("#kpi-month")).to_have_text("January 2026")
    expect(portfolio.locator("#kpis")).to_contain_text("$317.7 million")
    expect(portfolio.locator("#kpis b").get_by_text("Not available")).to_have_count(2)
    expect(slider).to_have_attribute("aria-valuetext", "January 2026")
    first = cells(portfolio, "#overview-table")[0]
    assert first[9:11] == ["Not available", "Not available"]


def test_delinquency_keeps_unknown_status_apart(portfolio):
    assert cells(portfolio, "#delinquency-table") == [
        [row["month"], *(share(row["delinquency"]["percent"][g]) for g in GROUPS), share(row["status_not_given"])]
        for row in DATA["monthly"]]
    readout = portfolio.locator("#delinquency-readout")
    expect(readout.locator("dt")).to_have_text(
        ["0 days", "1–30 days", "31–60 days", "61–90 days", "91+ days", "Status not reported"])
    slider = portfolio.get_by_label("Inspect delinquency month")
    slider.press("Home")
    for row in DATA["monthly"]:
        expect(readout.locator("dd").last).to_have_text(share(row["status_not_given"]))
        expect(readout.locator("dd").first).to_have_text(share(row["delinquency"]["percent"]["0"]))
        slider.press("ArrowRight")
    # Each column draws the five stated groups. The unknown share has no segment.
    expect(portfolio.locator("#delinquency-chart rect.segment")).to_have_count(50)


def test_migration_hides_nothing_behind_a_zero(portfolio):
    rows = cells(portfolio, "#migration-table")
    assert len(rows) == 5
    for group, row in zip(GROUPS, rows):
        source = DATA["transitions"][group]
        shares, combined = source["shares"]["percent"], source["shares"]["combined"]
        assert row[1] == f"{source['loan_months_rounded']:,}"
        for move, text in zip(MOVES, row[2:9]):
            if (group, move) in IMPOSSIBLE:
                assert text == "Not applicable"
            elif shares[move] is None:
                assert text == "Combined"
            else:
                assert text == share(shares[move])
        assert row[9].endswith(share(combined["percent"])) if combined else row[9] == "None"
    assert "Improved + Closed + Not reported" in rows[4][9]


def test_history_differences_in_percentage_points(portfolio):
    portfolio.get_by_label("Baseline month").select_option("2026-02")
    portfolio.get_by_label("Comparison month").select_option("2026-09")
    before, after = DATA["monthly"][1], DATA["monthly"][8]

    def difference(a, b, digits):
        if not isinstance(a, float) or not isinstance(b, float):
            return "Not available"
        value = round(b - a, digits)
        return (f"{'+' if value > 0 else '−' if value < 0 else ''}{abs(value):.{digits}f} pp")

    expected = [[label, share(before[key], 2), share(after[key], 2), difference(before[key], after[key], 2)]
                for label, key in (("Charge-off rate", "charge_off_rate_percent"), ("Net loss rate", "net_loss_rate_percent"))]
    for label, group in zip(("0 days", "1–30 days", "31–60 days", "61–90 days", "91+ days"), GROUPS):
        a, b = before["delinquency"]["percent"][group], after["delinquency"]["percent"][group]
        expected.append([label, share(a), share(b), difference(a, b, 1)])
    a, b = before["status_not_given"], after["status_not_given"]
    expected.append(["Status not reported", share(a), share(b), difference(a, b, 1)])
    assert cells(portfolio, "#difference-table") == expected

    portfolio.get_by_label("Measure").select_option(label="61–90 days")
    values = [row["delinquency"]["percent"]["61-90"] for row in DATA["monthly"]]
    assert cells(portfolio, "#history-table") == [
        [row["month"], share(value), difference(values[1], value, 1)] for row, value in zip(DATA["monthly"], values)]


def test_history_without_a_base_is_unavailable(portfolio):
    portfolio.get_by_label("Baseline month").select_option("2026-01")
    portfolio.get_by_label("Comparison month").select_option("2026-10")
    rows = cells(portfolio, "#difference-table")
    assert [row[3] for row in rows[:2]] == ["Not available"] * 2
    portfolio.get_by_label("Baseline month").select_option("2026-08")
    assert cells(portfolio, "#difference-table")[-1] == ["Status not reported", "Below 50 loans", "1.6%", "Not available"]
    # A withheld share leaves a gap. It is not drawn at zero.
    portfolio.get_by_label("Measure").select_option(label="Status not reported")
    shown = sum(isinstance(row["status_not_given"], float) for row in DATA["monthly"])
    assert shown < 10
    expect(portfolio.locator("#history-chart circle.point")).to_have_count(shown)


def changed(**values):
    return json.dumps({**DATA, **values}).encode()


@pytest.mark.parametrize("status, body", [
    (503, b'{"detail": "Published report unavailable"}'),
    (200, b"{"),
    (200, b"[]"),
    (200, b"null"),
    (200, changed(report_id="auto-transfer")),
    (200, changed(monthly=DATA["monthly"][:9])),
    (200, REPORT.read_bytes().replace(b"218783158", b"218783159")),
    (200, REPORT.read_bytes().replace(b'"improved": 0.0', b'"improved": 0.1')),
], ids=["missing", "cut", "list", "null", "identity", "nine-months", "one-digit", "one-share"])
def test_untrusted_report_shows_no_figures(page, status, body):
    page.route(ROUTE, lambda route: route.fulfill(status=status, body=body, content_type="application/json"))
    page.goto(page.url + "/portfolio")
    expect(page.locator("#status")).to_contain_text("No figures are shown")
    expect(page.locator("#report")).to_be_hidden()
    assert page.locator("#report td, #report dd, #report svg *").count() == 0
    page.unroute(ROUTE)
    page.get_by_role("button", name="Retry").click()
    expect(page.locator("#report")).to_be_visible()
    expect(page.locator("#overview-table tbody tr")).to_have_count(10)


def test_sidebar_and_keyboard(page):
    root = page.url
    link = page.locator("nav.rail").get_by_role("link", name="Auto Portfolio Risk")
    link.focus()
    page.keyboard.press("Enter")
    expect(page).to_have_url(root + "/portfolio")
    expect(page.locator("nav.rail [aria-current=page]")).to_have_text("Auto Portfolio Risk")
    expect(page.locator("#report")).to_be_visible()
    page.locator(".skip").focus()
    page.keyboard.press("Enter")
    expect(page.locator("main")).to_be_focused()
    page.set_viewport_size({"width": 1440, "height": 950})
    reached = []
    for _ in range(20):
        page.keyboard.press("Tab")
        reached.append(page.evaluate("document.activeElement.id"))
    controls = ["overview-month", "delinquency-month", "baseline", "comparison", "measure", "history-month"]
    assert [name for name in reached if name in controls] == controls


def test_layout_and_equivalent_tables(portfolio):
    for width in (1440, 1280, 1024, 768, 390):
        portfolio.set_viewport_size({"width": width, "height": 950})
        assert portfolio.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        # Charts redraw after the resize and stay inside their panel.
        for chart in portfolio.locator("svg.chart-plot").all():
            expect(chart).to_be_visible()
            box, panel = chart.bounding_box(), chart.locator("xpath=ancestor::section").bounding_box()
            assert box["x"] >= panel["x"] and box["x"] + box["width"] <= panel["x"] + panel["width"] + 1, width
    for chart in portfolio.locator("svg.chart-plot").all():
        table = portfolio.locator("#" + chart.get_attribute("aria-describedby"))
        expect(table).to_have_count(1)
        expect(table.locator("tbody tr")).to_have_count(10)


def test_only_a_click_on_a_chart_selects_a_month(portfolio):
    chart = portfolio.locator("#balance-chart svg")
    chart.scroll_into_view_if_needed()
    box = chart.bounding_box()
    first = {"x": 34 + (box["width"] - 40) / 20, "y": box["height"] / 2}
    chart.hover(position=first)
    expect(portfolio.locator("#kpi-month")).to_have_text("October 2026")
    chart.click(position=first)
    expect(portfolio.locator("#kpi-month")).to_have_text("January 2026")


def test_segments_keep_full_contrast_in_every_month(portfolio):
    segments = portfolio.locator("#delinquency-chart rect.segment")
    assert set(segments.evaluate_all("nodes => nodes.map(node => getComputedStyle(node).opacity)")) == {"1"}
    outline = portfolio.locator("#delinquency-chart rect.selection")
    expect(outline).to_have_count(1)
    october = outline.get_attribute("x")
    portfolio.get_by_label("Inspect delinquency month").press("Home")
    expect(outline).not_to_have_attribute("x", october)


def test_tables_fit_the_wide_layout(portfolio):
    portfolio.set_viewport_size({"width": 1440, "height": 950})
    assert portfolio.locator("#report .scroll").evaluate_all(
        "boxes => boxes.map(box => box.scrollWidth - box.clientWidth)") == [0] * 5


def test_failed_connection_shows_no_figures(page):
    page.route(ROUTE, lambda route: route.abort())
    page.goto(page.url + "/portfolio")
    expect(page.locator("#status")).to_have_text("The published report could not be read. No figures are shown.")
    expect(page.locator("#report")).to_be_hidden()


def test_missing_balance_header_states_the_rounding(portfolio):
    assert all(row["balance_not_given_rounded"] % 50 == 0 for row in DATA["monthly"])
    expect(portfolio.locator("#overview-table thead th").last).to_have_text(
        "Loans without a balance, rounded to the nearest 50 loans")
