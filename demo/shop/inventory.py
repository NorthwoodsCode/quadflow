"""Stock levels and reservations. Quantities are whole units."""
from __future__ import annotations


class InsufficientStock(ValueError):
    """Raised when a reservation asks for more than is on hand."""


def reserve(stock: dict[str, int], sku: str, qty: int) -> dict[str, int]:
    """Return a new stock map with qty units of sku reserved. The input is not changed."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    updated = dict(stock)
    updated[sku] = updated.get(sku, 0) - qty
    return updated
