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

.PHONY: monitor-multi
monitor-multi:
	.venv/bin/python -m aegis.monitor_multi

.PHONY: taiwan-panel
taiwan-panel:
	.venv/bin/python -m aegis.taiwan_panel

.PHONY: holdout-v2
holdout-v2:
	.venv/bin/python -m aegis.holdout_v2

.PHONY: api api-check
api:
	.venv/bin/python -m uvicorn aegis.api:app --host 127.0.0.1 --port 8000

api-check:
	.venv/bin/python -m pytest -q integration/test_serving.py

.PHONY: monitor
monitor:
	.venv/bin/python -m aegis.monitor

.PHONY: outcomes
outcomes:
	.venv/bin/python -m aegis.outcomes

.PHONY: segments
segments:
	.venv/bin/python -m aegis.segments

.PHONY: availability
availability:
	.venv/bin/python -m aegis.availability

.PHONY: demographics
demographics:
	.venv/bin/python -m aegis.demographics

.PHONY: capacity
capacity:
	.venv/bin/python -m aegis.capacity

.PHONY: loss-scenario
loss-scenario:
	.venv/bin/python -m aegis.loss_scenario examples/loss-scenario.json

.PHONY: loss-stress
loss-stress:
	.venv/bin/python -m aegis.loss_scenario examples/loss-scenario.json --stress examples/loss-stress.json

.PHONY: release-check
release-check:
	.venv/bin/python -m aegis.holdout --check
	$(MAKE) api-check

.PHONY: demo-check
demo-check:
	.venv/bin/python -m pytest -q tests/test_release_model.py integration/test_serving.py::test_v1_synthetic_release_predictions

.PHONY: taiwan-cards
taiwan-cards:
	.venv/bin/python -m aegis.taiwan_cards --output reports/fsc45209-market.json

.PHONY: browser-check
browser-check:
	.venv/bin/python -m pytest -q integration/test_browser.py
