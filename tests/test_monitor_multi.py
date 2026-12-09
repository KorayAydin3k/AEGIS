"""Checks for the multi-cohort monitor (monitor_multi.py).

This is population-shift monitoring for one fixed model against the frozen
validation cohort. Tests verify import and core functions only; full runs need
the UCI download.
"""
import json
from pathlib import Path

import numpy as np
import pytest

from aegis.api import EXAMPLE
from aegis.monitor_multi import read_accounts


def test_read_accounts_parses_jsonl(tmp_path):
    path = tmp_path / "batch.jsonl"
    rows = [EXAMPLE, EXAMPLE | {"PAY_0": -2, "BILL_AMT1": -120}]
    path.write_text("\n".join(map(json.dumps, rows)))
    arr = read_accounts(path)
    assert arr.shape == (2, 19)


def test_read_accounts_rejects_invalid(tmp_path):
    path = tmp_path / "batch.jsonl"
    path.write_text("not json\n")
    with pytest.raises(ValueError, match="Line 1"):
        read_accounts(path)


def test_read_accounts_rejects_empty(tmp_path):
    path = tmp_path / "batch.jsonl"
    path.write_text("\n\n")
    with pytest.raises(ValueError, match="at least one account"):
        read_accounts(path)
