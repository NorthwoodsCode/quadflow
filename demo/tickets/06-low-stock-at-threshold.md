# 06 Low-stock alert at the threshold

## Why
With a threshold of 2, SPOON-03 at exactly 2 units raises no alert. The spec says at or below.

## Acceptance
- `low_stock_alerts({"SPOON-03": 2}, 2)` returns one alert for SPOON-03.
- Quantities below the threshold still alert; above it stay quiet; alerts are sorted by SKU.
- A threshold of 0 alerts only on SKUs at 0.

## Scope
Builder may change `shop/notifications.py`. QA writes tests under `tests/qa/`.
