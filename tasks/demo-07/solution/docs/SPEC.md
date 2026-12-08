# Shop back office: specification

## 1. Scope

Customer names, order pricing, partial refunds, stock reservations, low-stock alerts and warehouse
picking for a small shop. Money is integer cents everywhere. Quantities are whole units.

## 2. Pricing (LOCKED)

Numbers in this section are locked. A change needs this file and the code changed together, with a
ticket that says why.

### 2.1 Order discount

Orders with a subtotal of at least 10000 cents ($100) get 10 percent off the subtotal, rounded down
to a whole cent. Smaller orders pay full price.

### 2.2 Loyalty tiers

A customer's tier is the highest row whose threshold their lifetime spend reaches.

| Lifetime spend (cents, at least) | Tier | Percent off |
|---|---|---|
| 0 | bronze | 0 |
| 50000 | silver | 2 |
| 200000 | gold | 5 |
| 500000 | platinum | 8 |

## 3. Refunds (LOCKED)

Returning some units of an order line refunds the proportional share of the line total, rounded
half up to a whole cent, never above the line total. Returning nothing refunds nothing.

## 4. Inventory

A reservation takes whole units from stock. Stock never goes below zero: a reservation that asks for
more than is on hand is refused with a clear error, and the stock is left unchanged.

## 5. Alerts

A low-stock alert is raised for every SKU whose quantity is at or below the threshold. Alerts are
sorted by SKU.

## 6. Picking

A pick list orders an order's lines the way a picker walks the warehouse: by aisle, then shelf,
then SKU. Producing the list must not change the order.
