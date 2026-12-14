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
