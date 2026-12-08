"""Stock alerts for the warehouse team."""
from __future__ import annotations


def low_stock_alerts(stock: dict[str, int], threshold: int) -> list[str]:
    """One alert per SKU whose quantity is at or below the threshold, sorted by SKU."""
    return [f"low stock: {sku} ({qty} left)" for sku, qty in sorted(stock.items()) if qty <= threshold]
