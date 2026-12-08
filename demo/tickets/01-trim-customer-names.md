# 01 Trim customer names

## Why
Greetings on receipts show names with their surrounding spaces, and a name typed as spaces only
greets nobody instead of "Guest".

## Acceptance
- `display_name("  Ada Okafor  ")` returns `Ada Okafor`.
- `display_name("   ")` and `display_name("")` return `Guest`; so does `None`.
- `python3 -B -m shop customers name "  Ada  "` prints `Ada`.
- Plain names are unchanged.

## Scope
Builder may change `shop/customers.py`. QA writes tests under `tests/qa/`.

## Out of scope
Anything about how names are stored.
