import json
from pathlib import Path
import shutil
import subprocess

import pytest

from aegis.decision_receipt import unique, verify
from aegis.intervention import build


@pytest.mark.skipif(not shutil.which("node"), reason="Node unavailable")
@pytest.mark.parametrize("args", [(), (5000, 0, 900), (0, 0, 0), (10000000000, 10000000000, 10000)])
def test_export_round_trip(args):
    code = Path("src/aegis/web/decision-receipt.js").read_text()
    data = build(*args)
    code += "\nconst input = " + json.dumps(data) + """
for (const mode of ["total","marginal"]) {
  input.rows.forEach((_, i) => console.log(JSON.stringify(decisionReceipt(input, i, mode))));
}
"""
    result = subprocess.run(["node", "--input-type=module"], input=code, text=True,
                            capture_output=True, check=True)
    receipts = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(receipts) == 8
    for i, item in enumerate(receipts):
        assert item["selection"]["scope"] == ("total" if i < 4 else "marginal")
        assert item["selection"]["to_percent"] == data["rows"][i % 4]["to_percent"]
        verify(item)


@pytest.mark.parametrize("section,key,bad", [
    ("selection", "from_percent", 10), ("scenario", "parent_report_sha256", "0" * 64),
    ("scenario", "capacity_sha256", "0" * 64), ("selection", "scope", "preview"),
    ("selection", "to_percent", 17), ("logistic", "net_cents", True),
    ("boosting", "break_even_bps", 0), ("assumptions", "conditional_success_bps", 1),
])
def test_conflict(section, key, bad):
    data = build()
    row = data.pop("rows")[2]
    receipt = {"schema": "aegis.sba-2022.decision.v1", "scenario": data,
               "selection": {"scope": "total", "from_percent": 0, "to_percent": 15},
               "results": {name: row[name]["total"] for name in ("logistic", "boosting")}}
    verify(receipt)
    target = {**receipt, **receipt["results"], "assumptions": data["assumptions"]}[section]
    target[key] = bad
    with pytest.raises(ValueError):
        verify(receipt)


def test_duplicate_fields():
    with pytest.raises(ValueError):
        json.loads('{"scope":"total","scope":"marginal"}', object_pairs_hook=unique)
