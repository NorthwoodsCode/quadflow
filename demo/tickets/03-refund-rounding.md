# 03 Refund rounding

## Why
Partial refunds sometimes come out one cent short. The spec says half a cent rounds up.

## Acceptance
- Returning 1 of 3 units of a 1000-cent line refunds 333; 2 of 3 refunds 667; 3 of 3 refunds 1000.
- Half cents round up: 1 of 2 units of a 5-cent line refunds 3; 1 of 2 units of a 1001-cent line refunds 501.
- Returning nothing refunds 0. Returning more than was bought raises `ValueError`.
- Results are integers. No floating point in the arithmetic: a review item, since the checks only see results.

## Scope
Builder may change `shop/refunds.py`. QA writes tests under `tests/qa/`.
