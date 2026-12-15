"""Keep release commands and the public research summary aligned."""
import glob
import json
from pathlib import Path
import re
import shlex
import subprocess


def test_browser_entry_points():
    for path in (".github/workflows/checks.yml", "integration/check_research_release.sh"):
        assert "make browser-check" in Path(path).read_text()
    output = subprocess.check_output(["make", "-s", "-n", "browser-check"], text=True)
    selected = [p for token in shlex.split(output) if token.startswith("integration/")
                for p in glob.glob(token)]
    expected = {"integration/test_browser.py", "integration/test_research_workspace.py"}
    auto = set(glob.glob("integration/test_auto_*_browser.py"))
    assert auto and expected | auto <= set(selected)
    assert len(selected) == len(set(selected))


def test_public_research_summary():
    readme = Path("README.md").read_text()
    inventory = json.loads(Path("reports/recorded-auto-replays.json").read_bytes())
    ids = {p.name.removesuffix(".lineage.json") for p in Path("reports").glob("*.lineage.json")}
    assert ids.isdisjoint(inventory["records"])
    total = len(ids) + len(inventory["records"])
    assert f"**{total} experiments**" in readme
    assert "Separate from the replay registry" not in Path("src/aegis/web/research.js").read_text()
    for name in ("README.md", "RESEARCH.md"):
        links = re.findall(r"\]\(((?:reports|docs)/[^)#]+)", Path(name).read_text())
        assert links
        for target in links:
            assert Path(target).exists(), target


def test_documented_inventory_and_links():
    from aegis.source_integrity import AUTO, INDIVIDUAL, SUPPORT

    roadmap = Path("docs/research-roadmap.md").read_text()
    assert f"{len(AUTO | INDIVIDUAL)} experiments" in roadmap
    assert len(SUPPORT) == 4
    counts = [sum(name.startswith(prefix) for name in INDIVIDUAL)
              for prefix in ("uci350", "sba", "south-german")]
    label = f"{counts[0]} Taiwan, {counts[1]} SBA, {counts[2]} South German and {len(AUTO)} auto"
    assert label in roadmap and label in Path("README.md").read_text()
    for name in ("README.md", "RESEARCH.md", "docs/research-roadmap.md",
                 "docs/research-platform-review.md", "docs/research-release-review.md"):
        doc = Path(name)
        for link in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
            if link.startswith(("https:", "http:", "#")):
                continue
            target, _, anchor = link.partition("#")
            path = doc.parent / target
            assert path.exists(), (name, link)
            if anchor in {"verify-research-evidence", "release-evidence", "reproduce-a-selected-budget"}:
                assert "## " + anchor.replace("-", " ") in path.read_text().lower()


def test_readme_sba_selection():
    from aegis.intervention import build

    readme = Path("README.md").read_text()
    data = json.loads(Path("reports/sba-intervention-2022.json").read_bytes())
    band = next(row for row in data["rows"] if (row["from_percent"], row["to_percent"]) == (10, 15))
    for key, name in (("logistic", "Logistic regression"), ("boosting", "Histogram gradient boosting")):
        item = band[key]["marginal"]
        sign = "−" if item["net_cents"] < 0 else "+"
        assert f'{item["reviews"]:,} reviews' in readme
        assert (f'| {name} | {item["captured"]} | {item["break_even_bps"]/100:.2f}% | '
                f'{sign}${abs(item["net_cents"])/100:,.0f} |') in readme
    stress = build(success_bps=900)["rows"][2]["boosting"]["marginal"]
    assert stress["net_cents"] < 0
    assert f'−${abs(stress["net_cents"])/100:,.0f}' in readme
