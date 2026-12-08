# 02 Discount at exactly $100

## Why
A customer with a $100.00 subtotal paid full price. The spec says orders of at least $100 get 10%
off.

## Acceptance
- `order_discount_cents(10000)` returns `1000`; `9999` returns `0`; `15000` returns `1500`; `0` returns `0`.
- The threshold is a named constant used in the comparison, not a bare number. This is a review
  item: no check can test it, the Reviewer must.

## Scope
Builder may change `shop/pricing.py`. QA writes tests under `tests/qa/`.
