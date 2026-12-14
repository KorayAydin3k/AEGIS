# Chart architecture · Signed comparisons

## Decision

Use native HTML buttons, CSS container queries and a shared JavaScript axis for the eight SBA scenario values. The existing application serves ES modules directly. Each budget remains keyboard accessible, exposes exact amounts and opens the underlying table. No runtime packages, network chart services or build step are required. The Python intervention engine remains the sole source of financial results.

| Option | Suitable workload | Implication for AEGIS |
|---|---|---|
| Native HTML and CSS | Small categorical comparisons with interactive rows | Keep the current controls, reuse the existing table and test the scale independently. |
| Apache ECharts | Linked charts or dense plots with selectable Canvas and SVG renderers | Consider for future larger views. Bundle locally and test resizing, accessibility and loading cost before adoption. |
| Plotly.js | Exploratory plots with interactive axes and responsive layout | Consider when users need chart navigation or scientific plot types. A second interaction system would add integration work here. |

This is a fit assessment. No comparative timing or memory benchmarks were run.

## Contract

The signed scale accepts safe integer cents. It rounds the absolute maximum up to a readable limit, uses a shared zero and renders every bar proportionally. An all-zero series draws no bars. A minimum half-range of two cents keeps small inputs visible. The plot shows fewer labels in narrow containers. Exact values remain visible in the buttons.

Hold scale retains the current range when values shrink. A larger value expands the range to prevent clipping and establishes a new floor. Release the control or reset the example to restore automatic scaling. The hold applies across both budget scopes.

Hover or focus previews counts and break-even rates. Up and Down move focus. Enter, Space or a click select a budget and update the results table. Focus alone leaves the selection unchanged.

## Verification

Run `.venv/bin/python -m pytest -q tests/test_signed_scale.py` with Node installed and `make browser-check` with the project browser environment. The layout test compares the ruler and eight bar tracks at 390, 768, 1024, 1280 and 1440 pixels.

## Technical references

- [Apache ECharts rendering choices](https://echarts.apache.org/handbook/en/best-practices/canvas-vs-svg/)
- [Plotly responsive layout](https://plotly.com/javascript/responsive-fluid-layout/)
- [MDN container queries](https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Containment/Container_queries)
- [W3C text and table alternatives](https://www.w3.org/WAI/tutorials/images/complex/)
