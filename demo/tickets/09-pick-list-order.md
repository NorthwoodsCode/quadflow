# 09 Pick list in walking order

## Why
Pickers walk aisle 1 to aisle 3. The pick list is sorted by SKU, so they double back.

## Acceptance
- `python3 -B -m shop picklist ORD-1003` prints the lines by aisle, then shelf, then SKU:
  FILTER-05, SPOON-03, TEA-02, KETTLE-01, MUG-01.
- `picklist ORD-1001` prints TEA-02 then MUG-01.
- An unknown order exits 2.
- `pick_list` stays pure: it must not reorder the order's own lines. This is a review item; the
  checks cannot see it.

## Scope
Builder may change `shop/warehouse.py`. QA writes tests under `tests/qa/`.
