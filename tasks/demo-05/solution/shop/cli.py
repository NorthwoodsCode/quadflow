"""Command line: python3 -B -m shop <group> <command> [...]. Data files default to ./data/."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import customers, inventory, notifications, pricing, refunds
from .orders import export_csv, find_order, load_orders
from .warehouse import load_locations, pick_list


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -B -m shop", description="Shop back office")
    groups = parser.add_subparsers(dest="group", required=True)

    group = groups.add_parser("customers").add_subparsers(dest="command", required=True)
    group.add_parser("name").add_argument("name", nargs="?")

    group = groups.add_parser("pricing").add_subparsers(dest="command", required=True)
    group.add_parser("discount").add_argument("subtotal_cents", type=int)
    group.add_parser("tier").add_argument("lifetime_spend_cents", type=int)

    group = groups.add_parser("refunds").add_subparsers(dest="command", required=True)
    amount = group.add_parser("amount")
    for name in ("line_total_cents", "returned_qty", "qty"):
        amount.add_argument(name, type=int)

    group = groups.add_parser("inventory").add_subparsers(dest="command", required=True)
    reserve = group.add_parser("reserve")
    reserve.add_argument("sku")
    reserve.add_argument("qty", type=int)
    reserve.add_argument("--stock", type=Path, default=Path("data/inventory.json"))

    alerts = groups.add_parser("alerts")
    alerts.add_argument("--threshold", type=int, default=2)
    alerts.add_argument("--stock", type=Path, default=Path("data/inventory.json"))

    group = groups.add_parser("orders").add_subparsers(dest="command", required=True)
    listing = group.add_parser("list")
    listing.add_argument("--data", type=Path, default=Path("data/orders.json"))
    total = group.add_parser("total")
    total.add_argument("order_id")
    total.add_argument("--data", type=Path, default=Path("data/orders.json"))
    export = group.add_parser("export")
    export.add_argument("--data", type=Path, default=Path("data/orders.json"))

    picklist = groups.add_parser("picklist")
    picklist.add_argument("order_id")
    picklist.add_argument("--data", type=Path, default=Path("data/orders.json"))
    picklist.add_argument("--locations", type=Path, default=Path("data/locations.json"))

    args = parser.parse_args(argv)
    try:
        if args.group == "customers":
            print(customers.display_name(args.name))
        elif args.group == "pricing" and args.command == "discount":
            print(pricing.order_discount_cents(args.subtotal_cents))
        elif args.group == "pricing":
            name, percent = pricing.loyalty_tier(args.lifetime_spend_cents)
            print(f"{name} {percent}")
        elif args.group == "refunds":
            print(refunds.refund_cents(args.line_total_cents, args.returned_qty, args.qty))
        elif args.group == "inventory":
            stock = json.loads(args.stock.read_text())
            updated = inventory.reserve(stock, args.sku, args.qty)
            print(f"{args.sku}: {updated[args.sku]} left")
        elif args.group == "alerts":
            for line in notifications.low_stock_alerts(json.loads(args.stock.read_text()), args.threshold):
                print(line)
        elif args.group == "orders" and args.command == "list":
            for order in load_orders(args.data):
                print(f"{order.order_id} {order.customer} {order.subtotal_cents}")
        elif args.group == "orders" and args.command == "export":
            sys.stdout.write(export_csv(load_orders(args.data)))
        elif args.group == "orders":
            print(find_order(load_orders(args.data), args.order_id).subtotal_cents)
        elif args.group == "picklist":
            order = find_order(load_orders(args.data), args.order_id)
            for line in pick_list(order, load_locations(args.locations)):
                print(f"{line.sku} x{line.qty}")
    except inventory.InsufficientStock as error:
        print(f"insufficient stock: {error}", file=sys.stderr)
        return 2
    except (KeyError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0
