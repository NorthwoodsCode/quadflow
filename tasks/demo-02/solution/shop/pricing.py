"""Order-level pricing rules. Money is integer cents."""
from __future__ import annotations

DISCOUNT_THRESHOLD_CENTS = 10_000
DISCOUNT_PERCENT = 10

# Lifetime spend threshold in cents, tier name, percent off. Mirrors docs/SPEC.md section 2.2.
LOYALTY_TIERS: tuple[tuple[int, str, int], ...] = (
    (0, "bronze", 0),
    (50_000, "silver", 2),
    (200_000, "gold", 5),
)


def order_discount_cents(subtotal_cents: int) -> int:
    """Orders of at least DISCOUNT_THRESHOLD_CENTS get DISCOUNT_PERCENT off the subtotal."""
    if subtotal_cents >= DISCOUNT_THRESHOLD_CENTS:
        return subtotal_cents * DISCOUNT_PERCENT // 100
    return 0


def loyalty_tier(lifetime_spend_cents: int) -> tuple[str, int]:
    """The tier a customer has earned from lifetime spend, and its percent off."""
    name, percent = LOYALTY_TIERS[0][1], LOYALTY_TIERS[0][2]
    for threshold, tier_name, tier_percent in LOYALTY_TIERS:
        if lifetime_spend_cents >= threshold:
            name, percent = tier_name, tier_percent
    return name, percent


def tier_table() -> list[list]:
    """The loyalty table as rows, for comparison with docs/SPEC.md."""
    return [list(row) for row in LOYALTY_TIERS]
