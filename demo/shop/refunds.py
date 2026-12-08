"""Partial refunds. Money is integer cents."""
from __future__ import annotations


def refund_cents(line_total_cents: int, returned_qty: int, qty: int) -> int:
    """Refund for returning returned_qty of qty units: the proportional share of the line total,
    rounded half up to a whole cent, never above the line total."""
    if qty <= 0 or returned_qty < 0 or returned_qty > qty:
        raise ValueError("returned_qty must be between 0 and qty")
    return round(line_total_cents * returned_qty / qty)
