# 07 Add a platinum loyalty tier

## Why
Customers past $5,000 lifetime spend should get 8 percent off.

## Acceptance
- `loyalty_tier(500000)` returns `("platinum", 8)`; so does any larger spend.
- Bronze, silver and gold are unchanged.
- `docs/SPEC.md` section 2.2 and `LOYALTY_TIERS` in `shop/pricing.py` agree row for row. A code
  change without the spec change fails acceptance.

## Scope
Builder may change `shop/pricing.py` and `docs/SPEC.md`. QA writes tests under `tests/qa/`.
