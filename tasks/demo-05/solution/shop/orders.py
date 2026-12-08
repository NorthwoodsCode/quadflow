"""Orders and their lines. Money is integer cents."""
from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class OrderLine:
    sku: str
    qty: int
    unit_price_cents: int

    @property
    def total_cents(self) -> int:
        return self.qty * self.unit_price_cents


@dataclass(frozen=True)
class Order:
    order_id: str
    customer: str
    lines: list[OrderLine]

    @property
    def subtotal_cents(self) -> int:
        return sum(line.total_cents for line in self.lines)


def load_orders(path: str | Path) -> list[Order]:
    """Read orders from the JSON file the shop exports."""
    data = json.loads(Path(path).read_text())
    return [Order(item["order_id"], item["customer"],
                  [OrderLine(line["sku"], line["qty"], line["unit_price_cents"]) for line in item["lines"]])
            for item in data]


def find_order(orders: list[Order], order_id: str) -> Order:
    for order in orders:
        if order.order_id == order_id:
            return order
    raise KeyError(order_id)


def export_csv(orders: list[Order]) -> str:
    """CSV of every order, sorted by order id: order_id,customer,subtotal_cents."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["order_id", "customer", "subtotal_cents"])
    for order in sorted(orders, key=lambda o: o.order_id):
        writer.writerow([order.order_id, order.customer, order.subtotal_cents])
    return buffer.getvalue()
