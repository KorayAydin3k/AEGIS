"""Verify the published SBA 2023 intercept-only calibration experiment."""
from pathlib import Path

from record_sba_2022 import SOURCES, record_replay


if __name__ == "__main__":
    generator = "benchmarks/sba_calibration_2023.py"
    script = "benchmarks/record_sba_calibration_2023.py"
    record_replay("sba-calibration-2023", Path("reports/sba-calibration-2023.json"),
                  generator, (*SOURCES, generator, script),
                  "First disbursement from January through September 2023", "python " + script)
