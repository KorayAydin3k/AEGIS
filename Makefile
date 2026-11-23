.PHONY: setup test audit
setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install -e '.[dev]'

test:
	.venv/bin/python -m pytest -q

audit:
	.venv/bin/aegis-audit

.PHONY: split
split:
	.venv/bin/python -m aegis.split

.PHONY: baseline
baseline:
	.venv/bin/python -m aegis.baseline

.PHONY: calibration
calibration:
	.venv/bin/python -m aegis.calibration

.PHONY: compare
compare:
	.venv/bin/python -m aegis.comparison

.PHONY: calibrate-xgb
calibrate-xgb:
	.venv/bin/python -m aegis.xgb_calibration

.PHONY: explain
explain:
	.venv/bin/python -m aegis.explain

.PHONY: operating-point
operating-point:
	.venv/bin/python -m aegis.operating_point

.PHONY: holdout
holdout:
	.venv/bin/python -m aegis.holdout
