# 05 Export orders as CSV

## Why
Finance wants the order list as a spreadsheet.

## Acceptance
- `python3 -B -m shop orders export` prints CSV to stdout: a header `order_id,customer,subtotal_cents`,
  then one row per order sorted by order id, subtotal in cents.
- `orders list` keeps working unchanged.
- QA tests must fail by assertion on the current code, so test the behaviour through the CLI rather
  than importing a function that does not exist yet.

## Scope
Builder may change `shop/orders.py` and `shop/cli.py`. QA writes tests under `tests/qa/`.
