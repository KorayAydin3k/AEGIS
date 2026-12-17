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


def test_registry_evaluation_cohorts(page):
    root = page.url
    for study, experiment, expected in [
        ("taiwan", "uci350-holdout", "6,000 customers · locked test · October 2005"),
        ("taiwan", "uci350-catboost-study", "6,000 customers · development validation · October 2005"),
        ("taiwan", "uci350-monitoring", "Reference partition"),
        ("german", "south-german-credit", "1,000 historical loans with pooled out-of-fold predictions"),
        ("sba", "sba-challengers", "2019-01-01 to 2019-10-01 (exclusive)"),
        ("sba", "sba-holdout-2022", "45,285 loans in calendar 2022"),
        ("sba", "sba-calibration-2023", "2023-01-01 to 2023-10-01 (exclusive)"),
    ]:
        page.goto(root + "/benchmarks?study=" + study)
        detail = page.locator("#" + experiment + " details").filter(has_text="Research evidence and reproduction")
        detail.get_by_text("Research evidence and reproduction").click()
        expect(detail).to_contain_text(expected)
        if experiment == "sba-calibration-2023":
            d = json.loads(Path("reports/sba-calibration-2023.json").read_bytes())
            expect(detail).to_contain_text(f"{d['calibration_loans']:,} loans first disbursed in {d['calibration_year']}")


def test_sba_replay_states(page):
    url = page.url + "/benchmarks?study=sba"
    record = json.loads(Path("reports/sba-holdout-2022.lineage.json").read_text())
    pattern = "**/api/v1/research/reports/sba-holdout-2022.lineage"
    for state, message in (("published", "matches the recorded replay"),
                           ("stale", "differs from the recorded replay"),
                           ("missing", "verification unavailable")):
        if state == "stale":
            page.route(pattern, lambda route: route.fulfill(json={**record, "report_sha256": "0" * 64}))
        if state == "missing":
            page.route(pattern, lambda route: route.fulfill(status=503))
        page.goto(url)
        panel = page.locator("#sba-holdout-2022")
        panel.get_by_text("Replay verification", exact=True).click()
        expect(panel.get_by_role("status")).to_contain_text(message)
        expect(panel.get_by_role("link", name="Open source report")).to_be_visible()
        page.unroute(pattern)


def test_taiwan_paired_model_differences(page):
    page.goto(page.url + "/benchmarks?study=taiwan")
    for study_id, direction in [
        ("uci350-comparison", "XGBoost minus logistic regression"),
        ("uci350-catboost-study", "CatBoost minus XGBoost"),
        ("uci350-forest-study", "Random forest minus XGBoost"),
    ]:
        report = json.loads(Path(f"reports/{study_id}.json").read_bytes())
        table = page.locator("#" + study_id).get_by_role("table", name="Paired differences · " + direction)
        loss = report.get("paired_log_loss") or report["paired_log_loss_xgb_minus_logistic"]
        rows = table.locator("tbody tr")
        expect(rows.first.get_by_role("cell")).to_have_text(
            [f"{loss[k]:.5f}" for k in ("mean_delta", "lower_95", "upper_95")])
        expect(rows).to_have_count(2 if "paired_capture" in report else 1)
        if "paired_capture" in report:
            expect(rows.last.get_by_role("cell")).to_have_text(
                [f"{100 * report['paired_capture'][k]:.2f}" for k in ("delta", "lower_95", "upper_95")])


def test_german_review_outcomes_match_report(page):
    page.goto(page.url + "/benchmarks?study=german")
    d = json.loads(Path("reports/south-german-credit.json").read_bytes())
    table = page.get_by_role("table", name="Out-of-fold review outcomes")
    for label, loans, bad in [
        ("Selected for review", d["reviewed"], d["bad_in_review"]),
        ("Outside review queue", d["loans"] - d["reviewed"], d["bad"] - d["bad_in_review"]),
    ]:
        row = table.get_by_role("row").filter(has=page.get_by_role("rowheader", name=label))
        expect(row.get_by_role("cell")).to_have_text([f"{loans:,}", f"{bad:,}", f"{bad / loans:.2%}"])
    expect(page.locator("#south-german-credit")).to_contain_text("oversampled bad credits.")


def test_german_replay_matches_published_report(page):
    page.goto(page.url + "/benchmarks?study=german")
    panel = page.locator("#south-german-credit")
    panel.get_by_text("Replay verification", exact=True).click()
    expect(panel.get_by_role("status")).to_contain_text("matches the recorded replay")
    expect(panel.get_by_role("link", name="Open replay record")).to_have_attribute(
        "href", "/api/v1/research/reports/south-german-credit.lineage")


def test_taiwan_locked_review_matrix(page):
    page.goto(page.url + "/benchmarks?study=taiwan")
    rows = page.get_by_role("table", name="Frozen review policy · observed outcomes").locator("tbody tr")
    review = json.loads(Path("reports/uci350-holdout.json").read_bytes())["review"]
    for i, keys in enumerate([("true_positive", "false_positive"), ("false_negative", "true_negative")]):
        expect(rows.nth(i).get_by_role("cell")).to_have_text([f"{review[key]:,}" for key in keys])


def test_holdout_intervals_match_report(page):
    page.goto(page.url + "/benchmarks?study=taiwan")
    d = json.loads(Path("reports/uci350-holdout.json").read_bytes())
    bootstrap = d["bootstrap"]
    panel = page.locator("#uci350-holdout")
    table = panel.get_by_role("table", name=f"Holdout bootstrap intervals ({bootstrap['coverage']:.0%})")
    for label, key, point, spec in [
        ("ROC-AUC", "roc_auc", d["metrics"]["roc_auc"], ".4f"),
        ("Brier score", "brier_score", d["metrics"]["brier_score"], ".4f"),
        ("Event capture", "recall", d["review"]["recall"], ".2%"),
    ]:
        bounds = bootstrap["intervals"][key]
        row = table.get_by_role("row").filter(has=page.get_by_role("rowheader", name=label))
        expect(row.get_by_role("cell")).to_have_text(
            [format(value, spec) for value in (point, bounds["lower"], bounds["upper"])])
    expect(panel).to_contain_text(f"{bootstrap['draws']:,} bootstrap draws · {bootstrap['method']}.")


def test_taiwan_locked_holdout_replay(page):
    page.goto(page.url + "/benchmarks?study=taiwan")
    panel = page.locator("#uci350-holdout")
    panel.get_by_text("Replay verification", exact=True).click()
    expect(panel.get_by_role("status")).to_contain_text("matches the recorded replay")
    expect(panel.get_by_role("link", name="Open replay record")).to_have_attribute(
        "href", "/api/v1/research/reports/uci350-holdout.lineage")


def test_sba_capacity_rows(page):
    page.goto(page.url + "/benchmarks?study=sba")
    panel = page.locator("#sba-holdout-2022")
    panel.get_by_text("Annual review capacity sensitivity", exact=True).click()
    rows = panel.get_by_role("table", name="Recorded charge-offs in each annual queue").locator("tbody tr")
    expect(rows).to_have_count(4)
    expect(rows.nth(1)).to_contain_text("+27")
    expect(rows.nth(1).get_by_role("cell").last).to_have_text("+2 to +56")
    bands = panel.get_by_role("table", name="Additional reviews and captured charge-offs by rank band")
    last = bands.locator("tbody tr").last
    expect(last.get_by_role("rowheader")).to_have_text("15–20%")
    expect(last.get_by_role("cell")).to_have_text(["2,264", "79", "28.7", "67", "33.8"])


def test_sba_break_even_scenario(page):
    page.goto(page.url + "/benchmarks?study=sba")
    page.get_by_text("Annual review capacity sensitivity", exact=True).click()
    page.get_by_text("Break-even review cost scenario", exact=True).click()
    cost = page.get_by_label("Cost per additional review (USD)")
    page.get_by_label("Review band").select_option(label="15–20%")
    cost.fill("10")
    expect(page.get_by_text("Additional review cost:", exact=False)).to_contain_text(
        "$22,640.00. Required average benefit per captured case: logistic regression $286.58, histogram boosting $337.91.")
    cost.fill("-1")
    expect(page.get_by_text("Enter a nonnegative cost", exact=False)).to_be_visible()


def test_methodology_overview_and_drilldown(page):
    page.goto(page.url + "/benchmarks")
    grid = page.locator(".methodology-grid")
    expect(grid.get_by_role("article")).to_have_count(4)
    expect(grid.get_by_role("link", name="Auto Credit Research", exact=True)).to_have_count(1)
    expect(grid).to_contain_text("A fixed calendar horizon is unspecified")
    expect(page.get_by_role("complementary")).to_contain_text("Explore Taiwan card market")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth") <= width
    for name, count in (("Taiwan credit card default", 6), ("SBA 7(a) small-business loans", 4),
                        ("South German Credit", 1)):
        grid.get_by_role("link", name=name, exact=True).first.click()
        expect(page.get_by_role("link", name="Open source report")).to_have_count(count)
        page.get_by_role("link", name="Study overview").click()
        expect(grid).to_be_visible()


def test_registry_coverage_and_filter(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#evidence-coverage")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text(
        "23/23 readable reports · Replay matches 23 · Report only 0 · Needs attention 0",
        timeout=30_000,
    )
    for kind, count in (("only", 0), ("issue", 0), ("all", 23), ("match", 23)):
        panel.locator("select").select_option(kind)
        expect(panel.locator("tbody tr:visible")).to_have_count(count)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    panel.get_by_role("link", name="uci350-holdout", exact=True).click()
    expect(page.locator("#uci350-holdout")).to_be_visible()


def test_rebuild_comparison_modes(page):
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#evidence-coverage")
    panel.locator("summary").click()
    record = json.loads(Path("reports/uci350-forest-study.lineage.json").read_bytes())
    labels = {"bytes": "Byte-identical", "json": "JSON equal", "numeric": "Within tolerance"}
    auto = json.loads(Path("reports/recorded-auto-replays.json").read_bytes())["records"]
    for mode, count in (("bytes", 5), ("json", 1), ("numeric", 0)):
        expected = count + int(record["comparison"] == mode)
        expected += sum(entry["comparison"] == mode for entry in auto.values())
        expect(panel.get_by_text("Replay match · " + labels[mode], exact=True)).to_have_count(expected, timeout=30_000)
    forest = panel.locator("tr").filter(has_text="uci350-forest-study")
    expect(forest).to_contain_text("Replay match · " + labels[record["comparison"]])
    panel.get_by_role("link", name="uci350-forest-study").click()
    page.get_by_text("Replay verification", exact=True).click()
    expect(page.locator("#uci350-forest-study")).to_contain_text(labels[record["comparison"]])
    if record["comparison"] == "numeric":
        expect(page.locator("#uci350-forest-study")).to_contain_text("Absolute tolerance")


def test_registry_coverage_recheck(page):
    record = json.loads(Path("reports/sba-holdout-2022.lineage.json").read_bytes())
    record["feature_contract"].reverse()
    stale = json.loads(Path("reports/uci350-holdout.lineage.json").read_bytes())
    stale["report_sha256"] = "0" * 64
    page.route("**/reports/uci350-holdout.lineage", lambda route: route.fulfill(json=stale))
    page.route("**/reports/sba-holdout-2022.lineage", lambda route: route.fulfill(json=record))
    page.route("**/reports/south-german-credit.lineage", lambda route: route.fulfill(status=503))
    page.route("**/reports/sba-calibration-2023", lambda route: route.fulfill(status=503))
    page.goto(page.url + "/benchmarks")
    panel = page.locator("#evidence-coverage")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("Needs attention 4", timeout=30_000)
    for message in ("Metadata conflict · feature order", "Digest mismatch", "Record unavailable", "Report unavailable"):
        expect(panel).to_contain_text(message)
    page.unroute_all()
    panel.get_by_role("button", name="Recheck reports").click()
    expect(panel.get_by_role("status")).to_contain_text("Needs attention 0", timeout=30_000)


def test_registry_experiment_links(page):
    page.goto(page.url + "/benchmarks")
    card = page.locator(".methodology-grid article").filter(has_text="SBA 7(a)")
    card.get_by_text("Browse experiments").click()
    card.get_by_role("link", name="Separate cohort · 2022").click()
    expect(page.locator("#experiments article")).to_have_count(1)
    expect(page.locator("#sba-holdout-2022").get_by_role("link", name="Open source report")).to_be_visible()
    page.reload()
    expect(page.locator("#sba-holdout-2022")).to_be_visible()
    page.get_by_role("link", name="View all experiments in this study").click()
    expect(page.locator("#experiments article")).to_have_count(4)
    page.goto(page.url + "&experiment=uci350-holdout")
    expect(page.get_by_text("Unknown experiment for this study.")).to_be_visible()
    expect(page.locator("#experiments article")).to_have_count(0)


def test_annual_result_from_command_center(page):
    page.get_by_role("link", name="Explore review capacity and evidence").click()
    panel = page.locator("#sba-holdout-2022")
    expect(panel.locator(".annual-result dd")).to_have_text(["4,529", "316", "343", "+27"])
    expect(panel).to_contain_text("+2 to +56")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 940})
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        for label in panel.locator(".annual-result dt").all():
            assert label.evaluate("el => el.offsetLeft === el.nextElementSibling.offsetLeft")


def test_account_waterfall_uses_api_contributions(page):
    with page.expect_response("**/api/v1/risk/explain") as response:
        page.select_option("#portfolio", "example")
    data = response.value.json()
    chart = page.locator("#waterfall")
    expect(chart).to_be_visible()
    steps = chart.locator("li:not(.total)")
    expect(steps.locator("span:first-child").filter(has_text="PAY_0")).to_have_count(1)
    expect(steps.locator("b")).to_have_text([
        ("+" if c["log_odds"] > 0 else "") + f"{c['log_odds']:.4f}" for c in data["contributions"]
    ])
    expect(chart.locator("#reconstructed")).to_contain_text(f"{data['default_probability']:.2%}")
    page.locator("#accountIndex").fill("2")
    expect(chart.locator("#reconstructed")).to_contain_text("14.94%")
    page.locator("#accountIndex").fill("3")
    expect(chart).to_be_hidden()


def test_feature_inspector_follows_api_and_account(page):
    with page.expect_response("**/api/v1/risk/explain") as response:
        page.select_option("#portfolio", "example")
    data = response.value.json()
    inputs = response.value.request.post_data_json
    controls = page.locator("#reasons button")
    detail = page.locator("#featureDetail")
    expect(controls).to_have_count(len(data["contributions"]))
    expect(controls.first).to_have_attribute("aria-pressed", "true")
    controls.first.press("ArrowDown")
    expect(controls.nth(1)).to_be_focused()
    expect(controls.nth(1)).to_have_attribute("aria-pressed", "true")
    running = data["base_log_odds"]
    for i, term in enumerate(data["contributions"]):
        controls.nth(i).click()
        end = running + term["log_odds"]
        expect(detail).to_contain_text(f"{running:.6f} → {end:.6f}")
        expect(detail).to_contain_text(term["feature"])
        running = end
    page.get_by_role("button", name="Inspect PAY_0 · September repayment status").click()
    expect(detail).to_contain_text(f"Status code {inputs['PAY_0']}")
    page.locator("#accountIndex").fill("2")
    expect(detail).to_contain_text("Account 2")
    expect(controls.first).to_have_attribute("aria-pressed", "true")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#accountIndex").fill("3")
    expect(detail).to_be_empty()


def test_validation_calibration_bins(page):
    page.goto(page.url + "/validation")
    report = json.loads(Path("reports/uci350-comparison.json").read_bytes())
    for key in ("xgboost", "logistic"):
        page.select_option("#calibrationModel", key)
        metrics = report["metrics"][key]
        expect(page.locator("#calibrationStatus")).to_contain_text(f"{metrics['ece_10_fixed_bins']:.2%}")
        rows = page.locator("#calibrationRows tr")
        expect(rows).to_have_count(10)
        for i, band in enumerate(metrics["bands"]):
            expect(rows.nth(i).locator("td")).to_have_text([
                f"{band['customers']:,}", f"{band['events']:,}", "",
                f"{band['mean_prediction']:.2%}", f"{band['observed_fraction']:.2%}",
            ])


def test_validation_rejects_wrong_calibration_split(page):
    report = json.loads(Path("reports/uci350-comparison.json").read_bytes())
    report["manifest_sha256"] = "0" * 64
    page.route("**/reports/uci350-comparison", lambda route: route.fulfill(json=report))
    page.goto(page.url + "/validation")
    expect(page.locator("#calibrationStatus")).to_contain_text("unavailable")
    expect(page.locator("#calibrationBody")).to_be_hidden()
    expect(page.locator("#capacityBudget")).to_be_enabled()


def test_audit_group_metrics_and_identity(page):
    page.goto(page.url + "/governance")
    expect(page.locator("#identity-status")).to_contain_text("match across both documents")
    page.locator("#identity-check summary").click()
    expect(page.locator("#identity-rows tr td:last-child")).to_have_text(["Match", "Match"])
    report = json.loads(Path("reports/uci350-demographics.json").read_bytes())
    for dimension, groups in report["groups"].items():
        page.select_option("#dimension", dimension)
        rows = page.locator("#group-metrics tr")
        expect(rows).to_have_count(len(groups))
        for i, group in enumerate(groups.values()):
            gap = group["mean_prediction_minus_observed"]
            cells = rows.nth(i).locator("td")
            expect(cells.nth(4)).to_have_text(f"{gap * 100:+.2f} pp")
            expect(cells.nth(2)).to_have_text(f"{group['mean_prediction']:.2%}")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_audit_identity_mismatch_and_missing_metrics(page):
    data = json.loads(Path("reports/uci350-demographics.json").read_bytes())
    data["policy_sha256"] = "0" * 64
    data["groups"]["recorded_sex"]["female"].update(mean_prediction_minus_observed=None, roc_auc=None)
    page.route("**/governance/demographics", lambda route: route.fulfill(json=data))
    page.goto(page.url + "/governance")
    expect(page.locator("#identity-status")).to_contain_text("Fingerprint mismatch")
    cells = page.locator("#group-metrics tr").first.locator("td")
    expect(cells.nth(4)).to_have_text("—")
    expect(cells.nth(4).locator("i")).to_have_count(0)
    expect(cells.last).to_have_text("—")


def test_audit_measure_intervals(page):
    page.goto(page.url + "/governance")
    data = json.loads(Path("reports/uci350-demographics.json").read_bytes())
    for dimension, groups in data["groups"].items():
        page.select_option("#dimension", dimension)
        for key in ("selection", "share_of_queue", "false_positive", "false_negative"):
            page.select_option("#audit-measure", key)
            lines = page.locator(".audit-line")
            expect(lines).to_have_count(len(groups))
            for i, group in enumerate(groups.values()):
                metric = group[key]
                cells = page.locator("#audit-rows tr").nth(i).locator("td")
                expect(cells.first).to_have_text(f"{metric['count']} / {metric['denominator']}")
                track = lines.nth(i).locator(".audit-track")
                point = track.locator("span").evaluate("el => parseFloat(el.style.left)")
                assert abs(point - 100 * metric["rate"]) < 0.001
                low, high = metric["wilson_95"]
                width = track.locator("i").evaluate("el => parseFloat(el.style.width)")
                assert abs(width - 100 * (high - low)) < 0.001


def test_undefined_audit_rate_has_no_marker(page):
    data = json.loads(Path("reports/uci350-demographics.json").read_bytes())
    data["groups"]["recorded_sex"]["female"]["false_negative"] = {
        "count": 0, "denominator": 0, "rate": None, "wilson_95": None,
    }
    page.route("**/governance/demographics", lambda route: route.fulfill(json=data))
    page.goto(page.url + "/governance")
    expect(page.locator("#audit-data")).to_be_visible()
    page.select_option("#audit-measure", "false_negative")
    expect(page.locator(".audit-line").first).to_contain_text("Undefined")
    expect(page.locator(".audit-track").first.locator("*")).to_have_count(0)


def test_monthly_outcome_status_switch(page):
    data = json.loads(Path("reports/uci350-outcomes.json").read_bytes())
    data["source"] = "Mixed status test fixture"
    data["cohorts"].extend([
        dict(score_month="2005-08", outcome_month="2005-09", predictions=4,
             matched_final_outcomes=3, status="incomplete", metrics=None),
        dict(score_month="2005-10", outcome_month="2005-11", predictions=2,
             matched_final_outcomes=0, status="awaiting_horizon", metrics=None),
    ])
    page.set_input_files("#monthly-file", {"name": "cohorts.json", "mimeType": "application/json",
                                           "buffer": json.dumps(data).encode()})
    metrics = page.locator("#monthly-metrics")
    expect(metrics).to_contain_text("414 / 1,327")
    for month, label, coverage in [("2005-08", "Incomplete matching", "75.00%"),
                                   ("2005-10", "Awaiting month close", "0.00%")]:
        page.select_option("#monthly-month", month)
        expect(page.locator("#monthly-state")).to_have_text(label)
        expect(page.locator("#monthly-percent")).to_have_text(coverage)
        expect(metrics).to_be_empty()
    page.select_option("#monthly-month", "2005-09")
    expect(page.locator("#monthly-state")).to_have_text("Complete")
    expect(metrics).to_contain_text("31.20%")


def test_market_comparison(page):
    page.goto(page.url + "/taiwan-cards")
    page.locator("#history summary").click()
    expect(page.locator("#trend")).to_be_visible()
    page.select_option("#peer", index=1)
    expect(page.locator("#comparison")).to_be_visible()
    for key, column in [("revolving_balance", 3), ("active_cards", 2), ("cards_in_circulation", 1)]:
        page.select_option("#trend-key", key)
        values = {}
        for row in page.locator("#institutions tr").all():
            cells = row.locator("th,td").all_text_contents()
            values[cells[0]] = int(cells[column].replace(",", ""))
        a, b = [values[page.locator(selector).text_content()] for selector in ("#primary-label", "#peer-label")]
        unit = "TWD million" if column == 3 else "cards"
        expected = ("+" if a > b else "") + f"{a-b:,} {unit}"
        expect(page.locator("#spread")).to_have_text(expected)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.select_option("#peer", "")
    expect(page.locator("#comparison")).to_be_hidden()


def test_market_comparison_gaps_and_snapshot(page):
    page.goto(page.url + "/taiwan-cards")
    page.locator("#history summary").click()
    expect(page.locator("#trend")).to_be_visible()
    data = {"csv_sha256": page.locator("#fingerprint").text_content(), "observations": []}
    page.route("**/taiwan-cards/history?*", lambda route: route.fulfill(json=data))
    page.select_option("#peer", index=1)
    expect(page.locator("#spread")).to_have_text("Unavailable")
    expect(page.locator("#peer-status")).to_contain_text("0 shared months")
    data["csv_sha256"] = "other"
    page.select_option("#peer", index=2)
    expect(page.locator("#peer-status")).to_contain_text("Comparison withheld")
    expect(page.locator("#comparison")).to_be_hidden()
    expect(page.locator("#trend")).to_be_visible()


def test_market_history_missing_month_and_units(page):
    page.goto(page.url + "/taiwan-cards")
    expect(page.locator("#observations")).to_be_visible()
    digest = page.locator("#fingerprint").text_content()
    data = {"csv_sha256": digest, "observations": [
        dict(month=date, revolving_balance=123, active_cards=456, cards_in_circulation=789)
        for date in ("2026-07", "2026-09")
    ]}
    page.route("**/taiwan-cards/history?*", lambda route: route.fulfill(json=data))
    page.locator("#history summary").click()
    output = page.locator("#trend-value")
    expect(output).to_contain_text("123 TWD million")
    page.locator("#trend-month").press("ArrowLeft")
    expect(output).to_have_text("August 2026 · No accepted observation")
    page.locator("#trend-month").press("ArrowLeft")
    page.select_option("#trend-key", "active_cards")
    expect(output).to_have_text("July 2026 · 456 cards")
    page.select_option("#trend-key", "cards_in_circulation")
    expect(output).to_have_text("July 2026 · 789 cards")
    expect(page.locator("#history-table tbody tr")).to_have_count(2)


def test_market_history_snapshot_mismatch(page):
    page.route("**/taiwan-cards/history?*", lambda route: route.fulfill(
        json={"csv_sha256": "0" * 64, "observations": []}))
    page.goto(page.url + "/taiwan-cards")
    page.locator("#history summary").click()
    expect(page.locator("#history-status")).to_contain_text("History withheld")
    expect(page.locator("#trend")).to_be_hidden()
    expect(page.locator("#history-table")).to_be_hidden()


def test_registry_detects_metadata_conflict_with_unchanged_bytes(page):
    record = json.loads(Path("reports/sba-holdout-2022.lineage.json").read_bytes())
    record["dataset_sha256_in_generator_order"].reverse()
    record["feature_contract"].reverse()
    page.route("**/reports/sba-holdout-2022.lineage", lambda route: route.fulfill(json=record))
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-holdout-2022")
    panel = page.locator("#sba-holdout-2022")
    panel.get_by_text("Replay verification", exact=True).click()
    expect(panel.get_by_role("status")).to_contain_text("feature order, source order")
    expect(panel.get_by_role("link", name="Open source report")).to_be_visible()
    expect(panel.locator(".annual-result dd").last).to_have_text("+27")


def test_registry_source_fingerprints(page):
    root = page.url
    for study, experiment in [("taiwan", "uci350-holdout"), ("sba", "sba-holdout-2022"),
                              ("sba", "sba-calibration-2023"), ("german", "south-german-credit")]:
        page.goto(root + f"/benchmarks?study={study}&experiment={experiment}")
        record = json.loads(Path(f"reports/{experiment}.lineage.json").read_bytes())
        panel = page.locator("#" + experiment)
        panel.get_by_text("Replay verification", exact=True).click()
        expect(panel.get_by_role("status")).to_contain_text("matches the recorded replay")
        sources = record.get("replay_source_sha256") or {"src/aegis/holdout.py": record["evaluator_sha256"]}
        for path, digest in sources.items():
            expect(panel).to_contain_text(path)
            expect(panel).to_contain_text(digest)


def test_sba_interval_chart(page):
    page.goto(page.url + "/benchmarks?study=sba")
    page.get_by_text("Annual review capacity sensitivity", exact=True).click()
    chart = page.locator("figure.capture-intervals")
    expect(chart).to_be_visible()
    expect(chart.locator(".interval-row")).to_have_count(4)
    expect(chart.locator(".interval-row > :last-child")).to_have_text(["+11", "+27", "+35", "+23"])
    page.set_viewport_size({"width": 390, "height": 900})
    assert chart.evaluate("el => el.scrollWidth <= el.clientWidth")


def test_sba_snapshot_audit(page):
    page.goto(page.url + "/benchmarks?study=sba")
    page.get_by_text("June to September 2026 snapshot audit", exact=True).click()
    audit = page.locator("#study-intro details")
    report = json.loads(Path("reports/sba-snapshot-revisions.json").read_bytes())
    expect(audit).to_contain_text(f"{report['matched']:,}")
    expect(audit.get_by_role("link", name="Open snapshot audit")).to_be_visible()
    queue = json.loads(Path("reports/sba-snapshot-queues.json").read_bytes())
    rows = audit.get_by_role("table").locator("tbody tr")
    expect(rows).to_have_count(2)
    for i, model in enumerate(queue["models"].values()):
        expect(rows.nth(i).get_by_role("cell").last).to_have_text(str(model["september_caught"]))


def test_changed_snapshot_with_same_count_withholds_queue(page):
    audit = json.loads(Path("reports/sba-snapshot-revisions.json").read_bytes())
    audit["changed"]["sector"] += 1
    page.route("**/api/v1/research/reports/sba-snapshot-revisions",
               lambda route: route.fulfill(json=audit))
    page.goto(page.url + "/benchmarks?study=sba")
    page.get_by_text("June to September 2026 snapshot audit", exact=True).click()
    panel = page.locator("#study-intro details")
    expect(panel).to_contain_text("Queue results withheld")
    expect(panel.get_by_role("table")).to_have_count(0)
    expect(panel.get_by_role("link", name="Open snapshot audit")).to_be_visible()


def test_sba_calibration_replay(page):
    page.goto(page.url + "/benchmarks?study=sba")
    panel = page.locator("#sba-calibration-2023")
    panel.get_by_text("Replay verification", exact=True).click()
    expect(panel.get_by_role("status")).to_contain_text("matches the recorded replay")
    expect(panel.get_by_role("link", name="Open replay record")).to_have_attribute(
        "href", "/api/v1/research/reports/sba-calibration-2023.lineage")


def test_sba_four_input_cohort_risk(page):
    page.goto(page.url + "/benchmarks?study=sba")
    table = page.locator("#sba-challengers").get_by_role("table", name="36-month charge-off risk by disbursement cohort")
    periods = json.loads(Path("reports/sba-challengers.json").read_bytes())["periods"]
    expect(table.locator("tbody tr")).to_have_count(len(periods))
    for p in periods:
        label = f"{p['start']} to {p['stop_exclusive']}"
        row = table.get_by_role("row").filter(has=page.get_by_role("rowheader", name=label, exact=True))
        models = p["models"]
        expect(row.get_by_role("cell")).to_have_text([
            f"{p['tested']:,}", f"{p['events']:,}", f"{p['observed_rate']:.2%}",
            f"{models['logistic_without_term']['mean_prediction']:.2%}",
            f"{models['hist_boost_without_term']['mean_prediction']:.2%}",
        ])


def test_sba_quarterly_calibration(page):
    page.goto(page.url + "/benchmarks?study=sba")
    table = page.get_by_role("table", name="Quarterly calibration by first disbursement")
    periods = json.loads(Path("reports/sba-calibration-2023.json").read_bytes())["periods"]
    expect(table.locator("tbody tr")).to_have_count(3)
    for quarter in ("Q1", "Q2", "Q3"):
        p = periods[quarter]
        row = table.get_by_role("row").filter(has=page.get_by_role("rowheader", name=quarter, exact=True))
        expect(row.get_by_role("cell")).to_have_text([
            f"{p['loans']:,}", f"{p['observed_rate']:.2%}", f"{p['raw']['mean_prediction']:.2%}",
            f"{p['calibrated']['mean_prediction']:.2%}", f"{p['raw']['log_loss']:.5f}",
            f"{p['calibrated']['log_loss']:.5f}",
        ])


def test_shared_workspace_navigation(page):
    root = page.url
    rail = page.locator("nav.rail")
    for path in ("", "/benchmarks", "/validation", "/governance", "/taiwan-cards"):
        page.goto(root + path)
        expect(rail.locator(".workspace-menu a")).to_have_count(10)
        expect(rail.locator("[aria-current]")).to_have_count(1)
        page.keyboard.press("Tab")
        expect(page.get_by_text("Skip to content")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("main")).to_be_focused()
    rail.get_by_text("SBA 2022").click()
    expect(rail.locator("[aria-current=location]")).to_have_text("SBA 2022")
    expect(page.locator("#sba-result")).to_be_visible()
    rail.get_by_text("Portfolio analytics").click()
    expect(rail.locator("[aria-current=location]")).to_have_text("Portfolio analytics")


def test_band_distribution_switch(page):
    page.locator("#chart button").first.click()
    page.get_by_role("button", name="Account share").click()
    expect(page.locator("#chart button").first).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#observedLegend")).to_be_hidden()
    expect(page.locator("#bandReadout")).to_contain_text("10.35%")
    page.select_option("#portfolio", "example")
    expect(page.locator("#source")).to_contain_text("Synthetic example")
    expect(page.locator("#chart .bar")).to_have_count(10)
    expect(page.locator("#bandReadout")).to_contain_text("50.00%")
    page.get_by_role("button", name="Default risk", exact=True).click()
    expect(page.locator("#chart .bar")).to_have_count(2)
    expect(page.locator("#observedLegend")).to_be_hidden()
    page.locator("#chart button").first.focus()
    expect(page.locator("#bandReadout")).to_contain_text("—")


def test_validation_capacity_switch(page):
    page.goto(page.url + "/validation")
    report = json.loads(Path("reports/uci350-capacity.json").read_bytes())
    expect(page.locator("#capacityBudget")).to_have_value("10")
    for scenario in report["scenarios"]:
        page.select_option("#capacityBudget", str(scenario["capacity_percent"]))
        expect(page.locator("#capacityStatus")).to_contain_text(f"{scenario['slots']:,} reviews")
        expect(page.locator("#capacityBars b")).to_have_text([
            f"{scenario[key]['event_capture']:.2%}" for key in ("status_only", "xgboost")
        ])


def test_wrong_capacity_booster_is_isolated(page):
    report = json.loads(Path("reports/uci350-capacity.json").read_bytes())
    report["booster_sha256"] = "0" * 64
    page.route("**/reports/uci350-capacity", lambda route: route.fulfill(json=report))
    page.goto(page.url + "/validation")
    expect(page.locator("#capacityStatus")).to_contain_text("unavailable")
    expect(page.locator("#capacityBudget")).to_be_disabled()
    expect(page.locator("#segments")).to_be_visible()


def test_governance_card_sections(page):
    page.goto(page.url + "/governance")
    picker = page.locator("#card-section")
    cards = page.locator("#sections article:visible")
    expect(cards).to_have_count(1)
    picker.select_option(label="Identity")
    expect(cards).to_contain_text(["booster SHA-256"])
    picker.select_option(label="Governance")
    expect(cards).to_contain_text(["Independent approval"])
    picker.select_option(label="All sections")
    expect(cards).to_have_count(6)
    page.get_by_role("link", name="Locked test and replay").click()
    expect(page.locator("#uci350-holdout")).to_be_visible()


def test_audit_survives_unavailable_model_card(page):
    page.route("**/governance/model-card", lambda route: route.fulfill(status=503))
    page.goto(page.url + "/governance")
    expect(page.locator("#card-status")).to_contain_text("unavailable")
    expect(page.locator("#card-section")).to_be_disabled()
    expect(page.locator("#audit-data")).to_be_visible()


def test_monitoring_distributions(page):
    page.get_by_role("link", name="Inspect score and input distributions").click()
    report = json.loads(Path("reports/uci350-monitoring.json").read_bytes())
    panel = page.locator("#uci350-monitoring")
    select = panel.get_by_role("combobox", name="Distribution")
    expect(select.locator("option")).to_have_count(len(report["features"]) + 1)
    for key in ("score", "PAY_0", "LIMIT_BAL"):
        select.select_option(key)
        series = report["score"] if key == "score" else report["features"][key]
        expect(panel.locator(".psi-panel p")).to_contain_text(f"{series['psi']:.6f}")
        for i, field in enumerate(("reference_counts", "current_counts"), 2):
            expect(panel.locator(f"tbody td:nth-child({i})")).to_have_text(
                [f"{n:,}" for n in series[field]])


def test_market_leader_drilldown(page):
    page.goto(page.url + "/taiwan-cards")
    leaders = page.locator("#leader-rows button")
    expect(leaders).to_have_count(5)
    for field, column in [("revolving_balance", 4), ("active_cards", 3), ("cards_in_circulation", 2)]:
        page.select_option("#order", field)
        values = page.locator(f"#institutions td:nth-child({column})").all_text_contents()
        expect(leaders.locator("b")).to_have_text(values[:5])
    name = leaders.nth(1).locator("span[lang]").inner_text()
    leaders.nth(1).click()
    expect(page.locator("#history-name option:checked")).to_have_text(name)
    expect(page.locator("#history-table")).to_be_visible()
    page.select_option("#order", "institution")
    expect(page.locator("#leaders")).to_be_hidden()


def test_loss_workspace_and_matched_stress(page):
    page.get_by_role("link", name="Expected loss", exact=True).click()
    page.get_by_role("button", name="Load example for Base").click()
    page.locator("#evaluate").click()
    expect(page.locator("#totals b")).to_have_text("2,700.00")
    page.select_option("#mode", "compare")
    expect(page.locator("#results")).to_be_hidden()
    stress = json.loads(Path("examples/loss-stress.json").read_bytes())
    stress["accounts"].reverse()
    page.locator("#editors summary").last.click()
    page.locator("#stress-json").fill(json.dumps(stress))
    page.locator("#evaluate").click()
    expect(page.locator("#totals b")).to_have_text(["2,700.00", "5,160.00", "2,460.00"])
    expect(page.locator("#results tbody td:last-child")).to_have_text(["500.00", "1,960.00"])
    stress["default_event"] = "Different event"
    page.locator("#stress-json").fill(json.dumps(stress))
    expect(page.locator("#results")).to_be_hidden()
    page.locator("#evaluate").click()
    expect(page.locator("#message")).to_contain_text("default_event")
    expect(page.locator("#results")).to_be_hidden()


def test_loss_workspace_import_and_precision(page):
    page.goto(page.url + "/scenarios")
    page.get_by_label("Import Base JSON").set_input_files(Path("examples/loss-scenario.json"))
    page.locator("#evaluate").click()
    expect(page.locator("#totals b")).to_have_text("2,700.00")
    page.locator("#editors summary").first.click()
    page.locator("#base-json").fill("{")
    page.locator("#evaluate").click()
    expect(page.locator("#message")).to_contain_text("Check the scenario JSON")
    expect(page.locator("#results")).to_be_hidden()


def test_registry_search_by_id_and_method(page):
    page.goto(page.url + "/benchmarks")
    search = page.get_by_label("Find experiments")
    entries = page.locator(".methodology-grid li:visible")
    search.fill("Taiwan development validation")
    expect(entries).to_have_count(4)
    search.fill("unknown-report")
    expect(page.locator(".registry-search")).to_contain_text("No matches")
    search.fill("SBA-holdout-2022")
    expect(entries).to_have_count(1)
    entries.get_by_role("link").click()
    panel = page.locator("#sba-holdout-2022")
    panel.get_by_text("Research evidence and reproduction").click()
    expect(panel).to_contain_text("Separately selected cohort")
    expect(panel).to_contain_text("36 months")


def test_temporal_sensitivity(page):
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-challengers")
    panel = page.locator("#temporal-sensitivity")
    panel.locator("summary").click()
    expect(panel).to_contain_text("+15 to +25")
    expect(panel.get_by_role("row").filter(has_text="2019 Jan–Sep").first).to_contain_text("+0.72")
    expect(panel).to_contain_text("+754")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 950})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_stale_temporal_sensitivity(page):
    data = json.loads(Path("reports/sba-temporal-sensitivity.json").read_bytes())
    data["parent_sha256"] = "0" * 64
    page.route("**/reports/sba-temporal-sensitivity", lambda route: route.fulfill(json=data))
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-challengers")
    panel = page.locator("#temporal-sensitivity")
    panel.locator("summary").click()
    expect(panel).to_contain_text("results withheld")
    expect(panel.locator("table")).to_have_count(0)
    expect(page.locator("#sba-challengers table").first).to_be_visible()


def test_monthly_timing_evidence(page):
    from datetime import date
    from aegis.cohort_replay import replay

    folder = Path("examples/synthetic-cohort")
    report = replay(folder / "metadata.csv", folder / "accounts.jsonl", date(2025, 1, 31),
                    "Example", synthetic=True)

    def upload():
        page.set_input_files("#monthly-file", {"name": "timing.json", "mimeType": "application/json",
                                              "buffer": json.dumps(report).encode()})

    upload()
    expect(page.locator("#monthly-origin")).to_contain_text("Synthetic demonstration")
    expect(page.locator("#monthly-timing")).to_contain_text("1 / 1")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 950})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    report["timing_audit"]["sample"] = "unverified"
    upload()
    expect(page.locator("#monthly-origin")).to_contain_text("Unverified source")
    report["timing_audit"]["outcome_months"]["2025-01"]["final_labels"] = 0
    upload()
    expect(page.locator("#monthly-status")).to_contain_text("Could not read")
    expect(page.locator("#monthly-result")).to_be_hidden()
    del report["timing_audit"]
    upload()
    expect(page.locator("#monthly-result")).to_be_visible()
    expect(page.locator("#monthly-audit")).to_be_hidden()


def test_intervention_simulator(page):
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-holdout-2022#intervention")
    panel = page.locator("#intervention")
    table = panel.get_by_role("table")
    expect(table).to_contain_text("$2,800.00")
    expect(table).to_contain_text("9.76%")
    rate = panel.get_by_label("Success among captured cases")
    rate.fill("9")
    expect(table).to_contain_text("-$8,800.00")
    expect(panel.get_by_role("slider")).to_have_value("9")
    panel.get_by_role("slider").press("Home")
    expect(rate).to_have_value("0")
    expect(table).to_contain_text("-$113,200.00")
    panel.get_by_text("Reset example", exact=True).click()
    expect(table).to_contain_text("$2,800.00")
    panel.get_by_label("Review scope").select_option("total")
    panel.locator(".sim-band").last.click()
    expect(table).to_contain_text("$73,150.00")
    with page.expect_download() as download:
        panel.get_by_text("Export JSON", exact=True).click()
    assert json.loads(download.value.path().read_bytes()) == json.loads(
        Path("reports/sba-intervention-2022.json").read_bytes())
    panel.get_by_label("Loss avoided per success").fill("0")
    expect(table).to_contain_text("Unattainable")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    rate.fill("100.01")
    expect(table).to_have_count(0)
    expect(panel.get_by_text("Export JSON", exact=True)).to_be_disabled()


def test_intervention_axis_and_focus(page):
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-holdout-2022#intervention")
    panel = page.locator("#intervention")
    ruler = panel.locator(".sim-ruler")
    expect(ruler.locator("span")).to_have_text(["-$100K", "-$50K", "$0", "$50K", "$100K"])
    bars = panel.locator(".sim-band")
    bars.nth(2).focus()
    page.keyboard.press("ArrowDown")
    expect(bars.nth(3)).to_be_focused()
    expect(panel.locator(".sim-readout")).to_contain_text("67 cases")
    expect(bars.nth(2)).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Enter")
    expect(bars.nth(3)).to_have_attribute("aria-pressed", "true")
    expect(panel.get_by_role("table")).to_contain_text("-$46,200.00")
    hold = panel.get_by_role("button", name="Hold scale")
    hold.click()
    panel.get_by_label("Review scope").select_option("total")
    expect(ruler.locator("span").last).to_have_text("$200K")
    panel.get_by_label("Review scope").select_option("marginal")
    expect(ruler.locator("span").last).to_have_text("$200K")
    hold.click()
    expect(ruler.locator("span").last).to_have_text("$100K")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 940})
        boxes = panel.locator(".sim-ruler, .sim-track").evaluate_all(
            "els => els.map(el => {const r=el.getBoundingClientRect();return [r.left,r.width]})")
        assert len(boxes) == 9
        assert all(abs(x - boxes[0][0]) < 1 and abs(w - boxes[0][1]) < 1 and w > 0 for x, w in boxes)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    panel.get_by_label("All-in cost per review").fill("0")
    panel.get_by_label("Success among captured cases").fill("0")
    expect(panel.locator(".sim-track i")).to_have_count(8)
    assert panel.locator(".sim-track i").evaluate_all("els => els.every(el => el.style.width === '0%')")


def test_intervention_retry(page):
    page.route("**/scenarios/sba-2022-intervention", lambda route: route.fulfill(status=503), times=1)
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-holdout-2022#intervention")
    panel = page.locator("#intervention")
    expect(panel.get_by_role("status")).to_contain_text("Scenario unavailable")
    panel.get_by_role("button", name="Retry").click()
    expect(panel.get_by_role("table")).to_contain_text("$2,800.00")


def test_sba_review_economics(page):
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-holdout-2022")
    page.get_by_text("Annual review capacity sensitivity", exact=True).click()
    panel = page.locator("#review-economics")
    panel.locator("summary").click()
    cost = panel.get_by_label("Review cost per loan (USD)")
    benefit = panel.get_by_label("Assumed benefit per captured case (USD)")
    submit = panel.get_by_role("button", name="Compare budgets")
    cost.fill("10")
    benefit.fill("200")
    submit.click()
    expect(panel.locator("table").first.locator("tbody tr").nth(1)).to_contain_text("$23,310.00")
    expect(panel.locator("table").last.locator("tbody tr").last).to_contain_text("-$9,240.00")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 950})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    cost.fill("1.001")
    expect(panel.locator("table")).to_have_count(0)
    submit.click()
    expect(panel.get_by_role("status")).to_contain_text("two decimal places")
    page.route("**/scenarios/sba-2022-review", lambda route: route.fulfill(status=503))
    cost.fill("0")
    submit.click()
    expect(panel.get_by_role("status")).to_contain_text("Could not verify")
    expect(panel.locator("table")).to_have_count(0)


def test_threshold_stability_panel(page):
    page.goto(page.url + "/benchmarks?study=taiwan&experiment=uci350-capacity")
    panel = page.locator("#threshold-stability")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("6,000 validation customers")
    frozen = panel.get_by_role("row").filter(has_text="Frozen")
    expect(frozen.get_by_role("cell")).to_have_text(["56.98%", "600", "0", "429", "32.33%"])
    for code, expected in (("below_2", "42"), ("at_least_2", "387")):
        panel.get_by_label("September repayment code").select_option(code)
        expect(frozen.get_by_role("cell").nth(3)).to_have_text(expected)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 950})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_threshold_stability_stale_parent(page):
    data = json.loads(Path("reports/uci350-threshold-stability.json").read_bytes())
    data["capacity_sha256"] = "0" * 64
    page.route("**/reports/uci350-threshold-stability", lambda route: route.fulfill(json=data))
    page.goto(page.url + "/benchmarks?study=taiwan&experiment=uci350-capacity")
    panel = page.locator("#threshold-stability")
    panel.locator("summary").click()
    expect(panel).to_contain_text("results withheld")
    expect(panel.locator("table")).to_have_count(0)
    expect(page.get_by_role("table", name="Validation queues")).to_be_visible()


def test_find_view_keyboard_and_deep_link(page):
    opener = page.locator(".find-view")
    opener.click()
    dialog = page.get_by_role("dialog", name="Workspace navigation")
    query = dialog.get_by_role("searchbox")
    expect(query).to_be_focused()
    query.fill("no such study")
    expect(dialog.get_by_role("status")).to_contain_text("No matches")
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()
    page.keyboard.press("Control+k")
    query.fill("sba economics")
    page.keyboard.press("ArrowDown")
    expect(dialog.get_by_role("link")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#review-economics input").first).to_be_visible()


def test_reliability_linked_table(page):
    page.goto(page.url + "/validation#calibrationPanel")
    report = json.loads(Path("reports/uci350-comparison.json").read_bytes())
    for model in ("logistic", "xgboost"):
        page.select_option("#calibrationModel", model)
        bins = report["metrics"][model]["bands"]
        points = page.locator("#reliability circle")
        expect(points).to_have_count(sum(b["customers"] > 0 for b in bins))
        points.nth(5).click()
        expect(page.locator("#calibrationRows tr").nth(5).locator("button")).to_have_attribute("aria-pressed", "true")
        gap = 100 * (bins[5]["observed_fraction"] - bins[5]["mean_prediction"])
        expect(page.locator("#reliability output")).to_contain_text(f"{gap:+.2f} pp")
        page.locator("#calibrationRows button").first.press("Enter")
        expect(points.first).to_have_class("active")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_distribution_change_and_original_shares(page):
    page.goto(page.url + "/benchmarks?study=taiwan&experiment=uci350-monitoring")
    expect(page.locator(".psi-change b").first).to_have_text("+0.35 pp")
    expect(page.locator(".psi-change b").nth(3)).to_have_text("-1.50 pp")
    page.select_option("#psi-mode", "share")
    expect(page.locator(".psi-bars i")).to_have_count(20)
    expect(page.locator(".psi-change")).to_have_count(0)
    page.select_option("#psi-mode", "gap")
    expect(page.locator(".psi-change b")).to_have_count(10)


def test_scenario_form_and_copy(page):
    page.goto(page.url + "/scenarios")
    page.get_by_role("button", name="Load example for Base").click()
    expect(page.get_by_label("Base PD row 1")).to_have_value("0.02")
    page.get_by_label("Add account to Base").click()
    page.get_by_label("Remove Base row 3").click()
    page.select_option("#mode", "compare")
    page.locator("#copy-base").click()
    expect(page.locator("#copy-base")).to_be_hidden()
    page.get_by_label("Stress Scenario ID").fill("stress-1")
    page.get_by_label("Stress Assumption source").fill("Synthetic sensitivity test")
    page.get_by_label("Stress PD row 1").fill("0.03")
    page.locator("#evaluate").click()
    expect(page.locator("#totals b")).to_have_text(["2,700.00", "3,050.00", "350.00"])
    page.get_by_label("Stress PD row 1").fill("1.01")
    expect(page.locator("#results")).to_be_hidden()
    page.locator("#evaluate").click()
    expect(page.locator("#message")).to_contain_text("accounts.0.pd")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_scenario_numeric_import_preserves_decimal_text(page):
    page.goto(page.url + "/scenarios")
    raw = Path("examples/loss-scenario.json").read_text().replace('"100000.00"', '9007199254740991.99')
    page.get_by_label("Import Base JSON").set_input_files(
        {"name": "exact.json", "mimeType": "application/json", "buffer": raw.encode()}
    )
    expect(page.locator("#base-json")).to_have_value(raw)
    expect(page.locator(".loss-fields").first).to_be_hidden()
    page.locator("#evaluate").click()
    expect(page.locator("#totals small")).to_contain_text("9,007,199,254,790,991.99")


def test_group_ablation_panel(page):
    page.goto(page.url + "/benchmarks?study=taiwan&experiment=uci350-capacity")
    panel = page.locator("#group-ablation")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("600 review slots")
    row = panel.get_by_role("row").filter(has_text="Repayment status")
    expect(row.get_by_role("cell")).to_have_text(
        ["338", "300", "25.47%", "-6.86", "-8.67 to -5.12"])
    panel.get_by_role("combobox").select_option("loss")
    expect(row.get_by_role("cell").nth(3)).to_have_text("+0.042694")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_group_ablation_retry_and_mismatch(page):
    url = "**/reports/uci350-group-ablation"
    page.route(url, lambda route: route.fulfill(status=503), times=1)
    page.goto(page.url + "/benchmarks?study=taiwan&experiment=uci350-capacity")
    panel = page.locator("#group-ablation")
    toggle = panel.locator("summary")
    toggle.click()
    expect(panel).to_contain_text("Close and reopen to retry")
    toggle.click()
    page.route(url, lambda route: route.fulfill(json={"research_id": "wrong"}))
    toggle.click()
    expect(panel).to_contain_text("Results withheld")
    expect(panel.locator("table")).to_have_count(0)
    expect(page.get_by_role("table", name="Validation queues")).to_be_visible()


def test_refit_stability_panel(page):
    page.goto(page.url + "/benchmarks?study=taiwan&experiment=uci350-capacity")
    panel = page.locator("#refit-stability")
    panel.locator("summary").click()
    expect(panel).to_contain_text("8 refits matched the original 429 events captured")
    expect(panel).to_contain_text("38–51 of 600")
    expect(panel.get_by_role("row").filter(has_text="Slots replaced").last).to_contain_text("50.00")
    selector = panel.get_by_label("Refit distribution")
    for option in selector.locator("option").all():
        selector.select_option(option.get_attribute("value"))
        chart = panel.locator("table").first
        expect(chart.locator("caption")).to_contain_text(option.inner_text())
        assert sum(map(int, chart.locator("tbody tr td:first-of-type").all_text_contents())) == 100
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_refit_stability_mismatch(page):
    page.route("**/reports/uci350-refit-stability", lambda route: route.fulfill(json={}))
    page.goto(page.url + "/benchmarks?study=taiwan&experiment=uci350-capacity")
    panel = page.locator("#refit-stability")
    panel.locator("summary").click()
    expect(panel).to_contain_text("Results withheld")
    expect(panel.locator("table")).to_have_count(0)
    expect(page.get_by_role("table", name="Validation queues")).to_be_visible()


def test_subgroup_stability_panel(page):
    page.goto(page.url + "/governance")
    panel = page.locator("#subgroup-stability")
    panel.locator("summary").click()
    expect(panel.get_by_role("status")).to_contain_text("100 refits")
    report = json.loads(Path("reports/uci350-subgroup-stability.json").read_bytes())
    for dimension, groups in report["groups"].items():
        panel.get_by_label("Breakdown").select_option(dimension)
        for key in ("exit_share", "selection", "capture"):
            panel.get_by_label("Indicator").select_option(key)
            for name, group in groups.items():
                label = {"below_2": "Below 2", "at_least_2": "2 or higher"}.get(name, name)
                row = panel.get_by_role("row").filter(has=page.get_by_role("rowheader", name=label, exact=True))
                expected = [f"{n:.2%}" for n in group[key]] if group[key] else ["Undefined"] * 3
                expect(row.locator("td:nth-last-child(-n+3)")).to_have_text(expected)
            count = sum(g[key] is not None for g in groups.values())
            expect(panel.locator(".audit-track span")).to_have_count(count)
    panel.get_by_label("Breakdown").select_option("education")
    panel.get_by_label("Indicator").select_option("exit_share")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_subgroup_stability_evidence_failure(page):
    page.goto(page.url + "/governance")
    url = "**/reports/uci350-refit-stability"
    page.route(url, lambda route: route.fulfill(status=503), times=1)
    toggle = page.locator("#subgroup-stability summary")
    toggle.click()
    expect(page.locator("#refit-status")).to_contain_text("Close and reopen")
    toggle.click()
    page.route(url, lambda route: route.fulfill(json={}))
    toggle.click()
    expect(page.locator("#refit-status")).to_contain_text("Results withheld")
    expect(page.locator("#refit-results")).to_be_hidden()
    expect(page.locator("#audit-data")).to_be_visible()


def test_supporting_registry_search_and_link(page):
    page.goto(page.url + "/benchmarks")
    section = page.locator("#supporting-evidence")
    expect(section.get_by_role("status")).to_contain_text("4 of 4 supporting replays matched")
    expect(page.locator(".registry-search")).to_contain_text("23 of 23 experiments")
    page.get_by_label("Find experiments").fill("uci350-refit-stability")
    expect(section.locator(".support-row:visible")).to_have_count(1)
    section.locator(".support-row:visible summary").click()
    expect(section).to_contain_text("python -m aegis.refit_stability")
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 930})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    section.get_by_role("link", name="Training sample stability").click()
    expect(page.locator("#refit-stability table").first).to_be_visible()


def test_supporting_registry_recheck(page):
    page.route("**/reports/sba-intervention-2022", lambda route: route.fulfill(json={}), times=1)
    page.goto(page.url + "/benchmarks")
    section = page.locator("#supporting-evidence")
    expect(section.get_by_role("status")).to_contain_text("3 of 4")
    expect(section.get_by_text("Needs attention", exact=True)).to_have_count(1)
    section.get_by_role("button").click()
    expect(section.get_by_role("status")).to_contain_text("4 of 4")


def test_intervention_selected_summary(page):
    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-holdout-2022#intervention")
    panel = page.locator("#intervention")
    selected = panel.get_by_role("status")
    values = selected.locator("strong")
    expect(values).to_have_text(["10% → 15%", "-$5,200.00", "$2,800.00"])
    expect(selected.locator(".sim-logistic")).to_contain_text("Costs not covered")
    expect(selected.locator(".sim-boosting")).to_contain_text("Costs covered")
    panel.locator(".sim-band").first.focus()
    expect(values.first).to_have_text("10% → 15%")
    page.keyboard.press("Enter")
    expect(values).to_have_text(["0% → 5%", "$85,750.00", "$96,750.00"])
    panel.get_by_label("Review scope").select_option("total")
    expect(values.first).to_have_text("5%")
    rate = panel.get_by_label("Success among captured cases")
    rate.fill("101")
    expect(values).to_have_count(0)
    expect(selected).to_contain_text("Enter USD")
    rate.fill("0")
    expect(panel.get_by_role("slider")).to_have_attribute("aria-valuetext", "0.00%")
    expect(values).to_have_text(["5%", "-$113,250.00", "-$113,250.00"])


def test_workspace_density_and_market_headers(page):
    root = page.url
    toggle = page.get_by_role("button", name="Compact tables", exact=True)
    page.goto(root + "/taiwan-cards")
    cell = page.locator("#institutions td").first
    expect(cell).to_be_visible()
    original = cell.inner_text()
    padding = "cell => parseFloat(getComputedStyle(cell).paddingTop)"
    normal = cell.evaluate(padding)
    expect(toggle).to_have_attribute("aria-pressed", "false")
    toggle.focus()
    page.keyboard.press("Space")
    expect(toggle).to_have_attribute("aria-pressed", "true")
    assert cell.evaluate(padding) < normal
    assert cell.inner_text() == original
    region = page.locator('#observations .scroll[aria-label="Institution data"]')
    assert region.evaluate("""el => {
        el.scrollTop = 200;
        const header = el.querySelector('thead th');
        return el.scrollTop > 0 && Math.abs(header.getBoundingClientRect().top -
            el.getBoundingClientRect().top) < 2;
    }""")
    for path in ("", "/benchmarks", "/validation", "/governance", "/scenarios"):
        page.goto(root + path)
        expect(toggle).to_have_attribute("aria-pressed", "true")
        for width in (1440, 1280, 1024, 768, 390):
            page.set_viewport_size({"width": width, "height": 950})
            assert page.locator(".mast").evaluate("e => e.scrollWidth <= e.clientWidth")
    toggle.click()
    page.reload()
    expect(toggle).to_have_attribute("aria-pressed", "false")


def test_density_without_storage(page):
    page.add_init_script("""Object.defineProperty(window, 'localStorage', {
        get() { throw new DOMException('Storage unavailable', 'SecurityError'); }
    });""")
    page.reload()
    toggle = page.get_by_role("button", name="Compact tables", exact=True)
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Find a view").click()
    expect(page.get_by_role("searchbox", name="Find a view")).to_be_focused()


def test_decision_receipt_download(page):
    from aegis.decision_receipt import verify

    page.goto(page.url + "/benchmarks?study=sba&experiment=sba-holdout-2022#intervention")
    panel = page.locator("#intervention")
    export = panel.get_by_role("button", name="Export selection")
    expect(export).to_be_enabled()
    panel.locator(".sim-band").first.focus()
    with page.expect_download() as event:
        export.click()
    assert event.value.suggested_filename == "sba-2022-marginal-10-15.json"
    receipt = json.loads(event.value.path().read_bytes())
    verify(receipt)
    assert receipt["results"]["boosting"]["net_cents"] == 280000
    panel.get_by_label("Review scope").select_option("total")
    panel.locator(".sim-band").last.click()
    rate = panel.get_by_label("Success among captured cases")
    rate.fill("101")
    expect(export).to_be_disabled()
    rate.fill("9")
    expect(export).to_be_enabled()
    with page.expect_download() as event:
        export.click()
    assert event.value.suggested_filename == "sba-2022-total-0-20.json"
    receipt = json.loads(event.value.path().read_bytes())
    verify(receipt)
    assert receipt["scenario"]["assumptions"]["conditional_success_bps"] == 900
