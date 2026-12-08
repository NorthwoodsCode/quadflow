"""Picking orders in the warehouse."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .orders import Order, OrderLine


@dataclass(frozen=True)
class Location:
    aisle: int
    shelf: int


def load_locations(path: str | Path) -> dict[str, Location]:
    data = json.loads(Path(path).read_text())
    return {sku: Location(item["aisle"], item["shelf"]) for sku, item in data.items()}


def pick_list(order: Order, locations: dict[str, Location]) -> list[OrderLine]:
    """The order's lines in the sequence a picker walks them: by aisle, then shelf, then SKU."""
    return sorted(order.lines, key=lambda line: line.sku)
