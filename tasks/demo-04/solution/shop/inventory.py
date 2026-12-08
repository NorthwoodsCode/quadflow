"""Stock levels and reservations. Quantities are whole units."""
from __future__ import annotations


class InsufficientStock(ValueError):
    """Raised when a reservation asks for more than is on hand."""


def reserve(stock: dict[str, int], sku: str, qty: int) -> dict[str, int]:
    """Return a new stock map with qty units of sku reserved. The input is not changed.

    Stock never goes below zero: asking for more than is on hand raises InsufficientStock."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    available = stock.get(sku, 0)
    if available < qty:
        raise InsufficientStock(f"{sku}: {available} on hand, {qty} requested")
    updated = dict(stock)
    updated[sku] = available - qty
    return updated
