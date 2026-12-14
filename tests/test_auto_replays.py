import importlib
import json

import pytest


@pytest.fixture
def replay(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("record_auto_replays")


def test_auto_replay_inventory(replay):
    book = json.loads(replay.INVENTORY.read_bytes())
    assert book["schema_version"] == 1
    assert book["source_sha256"] == replay.snapshot()
    assert len(book["records"]) == len(replay.JOBS) == 12
    for job in replay.JOBS:
        name = replay.report_id(job)
        published = (replay.ROOT / "reports" / (name + ".json")).read_bytes()
        assert book["records"][name] == replay.compare(job, published)
        with pytest.raises(ValueError, match="Byte mismatch"):
            replay.compare(job, published + b" ")


def test_reject_incomplete_auto_inventory(replay):
    with pytest.raises(ValueError, match="Incomplete"):
        replay.inventory({}, replay.snapshot())
