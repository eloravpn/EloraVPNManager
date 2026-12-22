# Complete order handling (phase 2) Implementation Plan

**Goal:** Every step of an order (edit, take payment, complete, cancel, refund) is one action that the server accepts only when it makes sense.

**Architecture:** The free status list goes away. Each step is its own endpoint with a status claim, so it happens once. Money moves through the same rows as phase 1.

**Spec:** [review, phase 2](../specs/2026-12-22-orders-payments-accounting-review.md#phase-2-complete-order-handling). Fixes O-03 to O-08, O-10 to O-12, U-01 to U-04.

**Owner decisions (2026-12-22):** refunding a completed order: the admin chooses the amount and the service is turned off. An invite reward already given stays. A canceled order gives its discount code back.

## Global constraints

- Python 3.9, Pydantic v1, SQLAlchemy 2.0; one new Alembic revision after `b3d7f9a1c5e2`.
- Customer text is Persian and escaped; one message per action.
- Security review before merge. Backend and panel ship together.

## Rules

| Status | Allowed actions |
|---|---|
| OPEN, PENDING | Edit, Take payment, Cancel |
| PAID | Complete by hand, Cancel |
| COMPLETED | Refund, while something is still charged on it |
| CANCELED | none |

- **Edit** never changes money. A new plan sets price, days and data from the plan; an unchanged plan keeps the price the order had, even if the plan's price changed since.
- **Take payment** sends the price the admin saw. If it changed meanwhile, it is refused.
- **Complete by hand** needs an account of that customer. It creates and renews nothing.
- **Refund** is at most what is still charged on the order. It turns the account off, except when:
  - a later delivered order runs on that account, or the account now belongs to someone else: it stays on, and the window says so;
  - a paid reserve is being delivered to it at this moment: the refund is refused for a few minutes.
  - A waiting reserve starts by itself once the account is off; the window says so.
  - A ban mark on the account is cleared, so lifting the ban does not turn a refunded service back on.
  - To give money back and keep the service on, the admin uses an adjustment.
- **Money refunded** no longer counts as a purchase for discount rules or for rewards not given yet.
- **Discount code:** the use is kept but marked returned. It no longer counts against the customer, the offer limit or the results. An ended offer still refuses it, and the message mentions the code only if it works again.

## Review focus

- Two clicks on Take payment, Complete or Refund act once; two part refunds never exceed the charge.
- An OPEN order can be saved as OPEN; another open order still blocks a second one.
- A failed payment or charge leaves the order OPEN, with no payment row.
- Refunding an old order does not cut a service that was renewed since.
- Returning a code twice does not lower the offer's counter twice.

## Tasks

1. **Data.** `order.refunded_amount` (BIGINT, 0) and `discount_use.returned_at`. Check on real PostgreSQL.
2. **Services** in `src/commerce/service.py`, tests in `tests/test_order_handling.py`:
   - `update_order(db, db_order, modify, db_service)`: OPEN and PENDING only
   - `pay_order(db, db_order, data, db_payment_account, admin) -> Order`
   - `complete_order(db, db_order, db_account, admin=None) -> Order`, used by the order job and by hand
   - `refund_order(db, db_order, data, admin) -> Order`, `get_refund_effect(db, db_order)`
   - `discount_service.return_use(db, db_order) -> Optional[str]`, called by `cancel_order`
3. **Routes.** `POST /orders/{id}/pay`, `/complete`, `/refund`; `GET /orders/{id}/pay-preview`, `/refund-preview`. `PUT /orders/{id}` answers 409 for a paid, completed or canceled order.
4. **Panel.** One window each for Take payment, Complete and Refund; the list shows only allowed actions; the order form edits OPEN and PENDING orders with a correct price; locked payments are fully read-only.
5. **Verify.** Full backend tests, panel tests, `CI=true` build, PostgreSQL migration and races, browser check, security review.

## Security review

No way was found to charge, credit or refund twice. Fixed after the review:

- The review job could undo a refund's shutdown if both ran at the same moment (`_mark_ban`).
- A refund could turn off a service whose reserve was completed at that moment (`get_refund_effect` reads the reserve first).
- A refund and a purchase with a code on the same account could block each other (weaker account lock).
- Picking the same plan again in the edit form showed today's price, days and size, while the server keeps the old ones.

Known, not changed: a paid reserve counts as a purchase for discount rules until it is canceled.
