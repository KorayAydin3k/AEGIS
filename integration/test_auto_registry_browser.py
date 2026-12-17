import hashlib
import json
from pathlib import Path

from playwright.sync_api import expect
from test_browser import workspace, page


def test_auto_registry_search(page):
    page.goto(page.url + "/benchmarks")
    expect(page.locator(".registry-search")).to_contain_text("23 of 23")
    search = page.get_by_label("Find experiments")
    search.fill("SEC ABS-EE")
    expect(page.locator(".methodology-grid li:visible")).to_have_count(12)
    search.fill("bridgecrest-2024-1-pilot")
    page.locator(".methodology-grid li:visible a").click()
    expect(page.locator("#auto-pilot table").first).to_be_visible()


def test_published_auto_digests_and_runners(page):
    root = page.url + "/benchmarks?study=auto&experiment="
    reports = sorted(Path("reports").glob("auto-*.json")) + [Path("reports/bridgecrest-2024-1-pilot.json")]
    assert len(reports) == 12
    for path in reports:
        pilot = path.stem.startswith("bridgecrest")
        page.goto(root + ("auto-pilot" if pilot else path.stem))
        panel = page.locator(".auto-evidence")
        panel.locator("summary").click()
        expect(panel).to_contain_text(hashlib.sha256(path.read_bytes()).hexdigest())
        expect(panel).to_contain_text("Replay match · Byte-identical")
        runner = "benchmarks/" + ("auto_panel" if pilot else path.stem.replace("-", "_"))
        assert Path(runner + ".py").exists()
        expect(panel.locator("code")).to_have_text(f".venv/bin/python {runner}.py --download --check")
        data = json.loads(path.read_bytes())
        for key, suffix in (("manifest_sha256", "sources"), ("source_manifest_sha256", "sources"),
                            ("plan_sha256", "plan")):
            if key in data:
                digest = hashlib.sha256(Path(f"{runner}_{suffix}.json").read_bytes()).hexdigest()
                assert data[key] == digest
                expect(panel).to_contain_text(digest)
    for width in (1440, 1280, 1024, 768, 390):
        page.set_viewport_size({"width": width, "height": 950})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_changed_auto_parent_and_retry(page):
    page.goto(page.url + "/benchmarks?study=auto&experiment=auto-sponsor")
    expect(page.locator("#auto-sponsor table").first).to_be_visible()
    page.route("**/reports/auto-transport", lambda route: route.fulfill(json={"research_id": "auto-transport"}), times=1)
    panel = page.locator(".auto-evidence")
    toggle = panel.locator("summary")
    toggle.click()
    expect(panel).to_contain_text("inconsistent")
    expect(panel.locator("code")).to_have_count(0)
    toggle.click()
    toggle.click()
    expect(panel).to_contain_text("Direct parent hashes match")


def test_auto_replay_integrity_and_pilot_route(page):
    book = json.loads(Path("reports/recorded-auto-replays.json").read_bytes())
    book["records"]["auto-transfer"]["rebuilt_sha256"] = "0" * 64
    del book["records"]["auto-external"]
    page.route("**/reports/recorded-auto-replays", lambda route: route.fulfill(json=book), times=1)
    page.goto(page.url + "/benchmarks")
    coverage = page.locator("#evidence-coverage")
    coverage.locator("summary").click()
    expect(coverage.get_by_role("status")).to_contain_text("Needs attention 2", timeout=30_000)
    expect(coverage).to_contain_text("Digest mismatch")
    expect(coverage).to_contain_text("Invalid record")
    coverage.get_by_role("button", name="Recheck reports").click()
    expect(coverage.get_by_role("status")).to_contain_text("Replay matches 23", timeout=30_000)
    coverage.get_by_role("link", name="bridgecrest-2024-1-pilot").click()
    expect(page.locator("#auto-pilot table").first).to_be_visible()
