# One consistent panel (phase 4) Implementation Plan

**Goal:** An order costs the same wherever it is created, and everything about one order is on one page.

**Architecture:** One function on the server makes every new order and its price. One panel form creates and edits orders, opened from Orders, Payments and Users. The details page reads what is already stored. No database change.

**Spec:** [review, phase 4](../specs/2026-12-22-orders-payments-accounting-review.md#phase-4-one-consistent-panel). Fixes U-06 to U-08.

## Global constraints

- Python 3.9, Pydantic v1, SQLAlchemy 2.0; React 18, MUI 5, Formik. No new dependency, no migration.
- Security review before merge. Backend and panel ship together.

## Rules

- **Price:** plan discount (never above the price), then fixed discount, then code, then percent of what is left, rounded half up. The panel preview and the server give the same number.
- **Too large a discount is refused** on both ways to create an order. Before, Payments made such an order free.
- **A price that changed** since the form was opened is refused, so an order never costs more than the admin saw.
- **Paid amount:** what is charged on the order and not given back, from its own transactions. A payment linked to an order only fills the balance, so it does not count.
- **Order search:** order ID, customer (name, username, Telegram, phone, ID), account email and service. An exact order ID comes first.
- **History:** only dates that are stored. The time of completion is not stored, so it is not shown as one.

## Review focus

- Same input through `POST /orders/` and `POST /payments/with-order` stores the same price: half amounts, plan discount above the price, typed price without a plan.
- A bot purchase with a code costs what it did before.
- An order whose customer, service or account is missing still opens and is still found by ID.
- A reversed payment shows both its rows on the order it was made for.
- A customer in debt who pays the exact price still needs the debt tick.
- The paid amount does not disappear from the list after an action.

## Tasks

1. **Price** (`src/commerce/service.py`, `schemas.py`, `tests/test_order_views.py`): `_new_order(...)` used by `create_order` and `create_payment_with_order`; `OrderCreate.discount_percent`.
2. **List and details** (`src/commerce/reports.py`, `router.py`, `src/users/service.py`): `paid_amount` in the list, search, `GET /orders/{id}/details`.
3. **Form** (`panel/src/pages/orders/add_edit`): "Record a payment now" switch. `payments/add_edit` keeps payments only. `payments/add_edit_v2` is removed.
4. **Page and links** (`panel/src/pages/orders/details`, routes, the grids and the three lists), colours in one place.
