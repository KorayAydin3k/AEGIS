"""Check every figure on the concentration page against the published report."""
import hashlib
import json
from pathlib import Path

from playwright.sync_api import expect
import pytest
from test_browser import workspace, page

REPORT = Path("reports/portfolio-concentration.json")
DATA = json.loads(REPORT.read_bytes())
ROUTE = "**/api/v1/research/reports/portfolio-concentration"
TABLES = {"state": "#state-table", "make": "#make-table", "original_amount": "#original_amount-table", "model_year": "#model_year-table"}


def cells(page, table):
    return page.locator(f"{table} tbody tr").evaluate_all(
        "rows => rows.map(row => Array.from(row.cells, cell => cell.textContent.trim()))")


@pytest.fixture
def concentration(page):
    page.goto(page.url + "/concentration")
    expect(page.locator("#report")).to_be_visible()
    return page


def test_sections_state_observed_data(concentration):
    errors, requests = [], []
    concentration.on("pageerror", lambda error: errors.append(str(error)))
    concentration.on("request", lambda request: requests.append(request.url))
    concentration.reload()
    expect(concentration.locator("#report")).to_be_visible()
    sections = concentration.locator("main section")
    expect(sections.locator("h2")).to_have_text(["October 2026 Overview", "State", "Vehicle Make", "Original Loan Amount",
                                                 "Vehicle Model Year", "Largest Loans", "Ten-Month Concentration"])
    for i in range(7):
        expect(sections.nth(i).locator(".observed")).to_have_text("Observed Data")
    assert [url for url in requests if "/api/" in url] == [url for url in requests if url.endswith("/portfolio-concentration")]
    assert not errors


def test_group_tables_match_the_report(concentration):
    for name, table in TABLES.items():
        rows = cells(concentration, table)
        source = DATA["dimensions"][name]
        assert [row[1:] for row in rows] == [[f"{row['share_percent']:.1f}%", f"{row['loans_rounded']:,}"] for row in source]
        for row, item in zip(rows, source):
            assert row[0] == item["group"] or name == "state" and row[0].endswith(f"({item['group']})")
        bars = concentration.locator(f"{table} .share-bar").evaluate_all("nodes => nodes.map(node => node.getBoundingClientRect().width)")
        largest = max(row["share_percent"] for row in source)
        for width, item in zip(bars, source):
            assert width == pytest.approx(max(bars) * item["share_percent"] / largest, abs=1)
        expect(concentration.locator(f"{table} thead")).to_contain_text("rounded to the nearest 50")


def test_overview_and_largest_loans(concentration):
    last = {name: rows[-1] for name, rows in DATA["series"].items()}
    expect(concentration.locator("#kpis b")).to_have_text([
        f"${DATA['active_balance'] / 1e6:.1f} million", f"{last['state']['top5_percent']:.1f}%",
        f"{last['make']['top5_percent']:.1f}%", f"{DATA['largest_loans'][0]['share_percent']:.1f}%"])
    assert cells(concentration, "#largest-table") == [
        [f"Largest {row['percent_of_loans']}%", f"{row['loans_rounded']:,}", f"{row['share_percent']:.1f}%"] for row in DATA["largest_loans"]]


def test_series_and_the_caveat_beside_it(concentration):
    state, make = DATA["series"]["state"], DATA["series"]["make"]
    assert cells(concentration, "#series-table") == [
        [a["month"], *(text for row in (a, b) for text in (f"{row['top5_percent']:.1f}%", f"{row['top10_percent']:.1f}%", f"{row['hhi']:,}"))]
        for a, b in zip(state, make)]
    caveat = concentration.locator("section", has=concentration.locator("#series-table")).locator(".reading")
    expect(caveat).to_be_visible()
    for text in ("ranked anew in every month", "not the performance of a fixed set", "rough estimate", "counts Other as one group"):
        expect(caveat).to_contain_text(text)


def test_source_lists_every_note(concentration):
    concentration.locator("#source summary").click()
    for note in DATA["notes"]:
        expect(concentration.locator("#source")).to_contain_text(note)
    for key in ("source_manifest_sha256", "portfolio_report_sha256"):
        expect(concentration.locator("#source")).to_contain_text(DATA[key])


@pytest.mark.parametrize("status, body", [
    (503, b"{}"), (200, b"{"), (200, b"null"), (200, json.dumps({**DATA, "report_id": "portfolio-auto"}).encode()),
    (200, REPORT.read_bytes() + b" "), (0, b"")], ids=["missing", "cut", "null", "identity", "one-byte", "connection"])
def test_untrusted_report_shows_no_figures(page, status, body):
    page.route(ROUTE, lambda route: route.fulfill(status=status, body=body) if status else route.abort())
    page.goto(page.url + "/concentration")
    expect(page.locator("#status")).to_contain_text("No figures are shown")
    expect(page.locator("#report")).to_be_hidden()
    assert page.locator("#report td, #report dd, #kpis b").count() == 0
    page.unroute(ROUTE)
    page.get_by_role("button", name="Retry").click()
    expect(page.locator("#report")).to_be_visible()


def open_changed(page, report):
    """The page accepts one pinned report, so the script gets the digest of the changed one."""
    changed = json.dumps(report).encode()
    script = Path("src/aegis/web/concentration.js").read_text(encoding="utf-8")
    pinned = hashlib.sha256(REPORT.read_bytes()).hexdigest()
    assert script.count(pinned) == 1
    page.route("**/assets/concentration.js", lambda route: route.fulfill(
        content_type="text/javascript", body=script.replace(pinned, hashlib.sha256(changed).hexdigest())))
    page.route(ROUTE, lambda route: route.fulfill(content_type="application/json", body=changed))
    page.goto(page.url + "/concentration")
    expect(page.locator("#report")).to_be_visible()
    expect(page.locator("#status")).to_be_hidden()


def figures(page):
    """Every figure on the page by place."""
    found = {("kpi", i): text for i, text in enumerate(page.locator("#kpis b").all_text_contents())}
    for table in (*TABLES.values(), "#largest-table", "#series-table"):
        found |= {(table, i, j): text for i, row in enumerate(cells(page, table)) for j, text in enumerate(row)}
    return found


@pytest.mark.parametrize("path, places", [
    (("series", "state", 9, "top5_percent"), {("kpi", 1), ("#series-table", 9, 1)}),
    (("series", "make", 9, "top5_percent"), {("kpi", 2), ("#series-table", 9, 4)}),
    (("series", "state", 9, "top10_percent"), {("#series-table", 9, 2)}),
    (("series", "make", 3, "top10_percent"), {("#series-table", 3, 5)}),
    (("largest_loans", 0), {("kpi", 3), ("#largest-table", 0, 1), ("#largest-table", 0, 2)}),
    (("largest_loans", 2), {("#largest-table", 2, 1), ("#largest-table", 2, 2)}),
], ids=["state top 5", "make top 5", "state top 10", "make top 10", "largest 1%", "largest 10%"])
def test_a_null_metric_is_not_available_and_changes_nothing_else(page, path, places):
    root = page.url
    page.goto(root + "/concentration")
    expect(page.locator("#report")).to_be_visible()
    before = figures(page)
    page.goto(root)
    report = json.loads(REPORT.read_bytes())
    *parents, last = path
    node = report
    for key in parents:
        node = node[key]
    if path[0] == "largest_loans":
        node[last].update(loans_rounded=None, share_percent=None)
    else:
        node[last] = None
    open_changed(page, report)
    assert figures(page) == before | dict.fromkeys(places, "Not available")
    for section in page.locator("main section").all():
        expect(section).to_be_visible()


def test_withheld_model_years_leave_the_rest_visible(page):
    open_changed(page, {**DATA, "dimensions": {**DATA["dimensions"], "model_year": None}})
    section = page.locator("section", has=page.locator("#model_year-title"))
    expect(section.locator(".withheld")).to_be_visible()
    expect(section.locator(".withheld")).to_contain_text("withheld")
    expect(section.locator("table")).to_be_hidden()
    expect(section.locator("[tabindex]")).to_be_hidden()
    assert section.locator("td").count() == 0
    for name in ("state", "make", "original_amount"):
        assert len(cells(page, TABLES[name])) == len(DATA["dimensions"][name])
    assert page.locator("#kpis b").count() == 4
    assert len(cells(page, "#largest-table")) == 3 and len(cells(page, "#series-table")) == 10


def test_model_years_show_no_notice_when_published(concentration):
    expect(concentration.locator(".withheld")).to_be_hidden()
    expect(concentration.locator("#model_year-table")).to_be_visible()


def test_sidebar_and_keyboard(page):
    root = page.url
    link = page.locator("nav.rail").get_by_role("link", name="Auto Concentration")
    link.focus()
    page.keyboard.press("Enter")
    expect(page).to_have_url(root + "/concentration")
    expect(page.locator("nav.rail [aria-current=page]")).to_have_text("Auto Concentration")
    page.goto(root + "/portfolio")
    expect(page.locator("nav.rail [aria-current=page]")).to_have_text("Auto Portfolio Risk")
    expect(page.locator("nav.rail").get_by_role("link", name="Auto Concentration")).to_be_visible()


def test_layout(concentration):
    for width in (1440, 1280, 1024, 768, 390):
        concentration.set_viewport_size({"width": width, "height": 950})
        assert concentration.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        hidden = concentration.locator("#report .scroll").evaluate_all("boxes => boxes.filter(box => box.scrollWidth > box.clientWidth + 1).map(box => box.ariaLabel)")
        assert hidden == [] if width >= 1280 else set(hidden) <= {"Ten-month series"}, (width, hidden)
