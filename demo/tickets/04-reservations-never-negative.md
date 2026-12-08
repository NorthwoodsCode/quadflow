# 04 Reservations never go negative

## Why
`inventory reserve TEA-02 1` reports `-1 left`. The spec says stock never goes below zero and an
oversell is refused.

## Acceptance
- Reserving within stock reduces it; reserving exactly the stock leaves 0.
- Reserving more than is on hand, or an unknown SKU, raises `InsufficientStock` and leaves the input unchanged.
- The CLI exits 2 with `insufficient stock` on stderr in that case.
- A non-positive quantity still raises `ValueError`.

## Scope
Builder may change `shop/inventory.py`.

The existing `tests/test_inventory.py` asserts the oversell as if it were correct, so it will fail
once the code is right. This ticket hands that file to QA: QA owns `tests/test_inventory.py` and
`tests/qa/`, the baseline check excludes `test_inventory.py`, and a separate check runs that file
after QA has fixed it.
