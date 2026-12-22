# Ledger corrections (phase 1) Implementation Plan

**Goal:** Replace Delete for orders, payments and transactions with cancel, reverse and adjust, so a balance always equals the sum of its transactions.

**Architecture:** Corrections are new rows in `transaction` (type `ADJUSTMENT`). Status claims make each action happen once. The panel shows one confirmation window for cancel and reverse, fed by a preview endpoint.

**Spec:** [review, sections 5 and 6](../specs/2026-12-22-orders-payments-accounting-review.md), built with the default owner answers.

## Global constraints

- Python 3.9, Pydantic v1, SQLAlchemy 2.0; new Alembic revision after `c6f1d8a3e5b2`.
- Customer text is Persian; reasons are HTML-escaped. A reason is required, 300 characters at most.
- Security review before merge.

## Review focus

- Two clicks on reverse, cancel or adjust change the balance once.
- Money already returned on an order lowers its refund, never below 0.
- A payment with no transaction can be reversed; the balance stays.
- A customer canceling their own reserve still gets one message.
- A bonus removed with its payment comes back once.

## Tasks

1. **Data.** `transaction`: `created_by`, `reason`, `reverses_transaction_id` (unique), `request_id` (unique). `order`: `canceled_by`, `cancel_reason`. Enum value `adjustment`. Check on real PostgreSQL. Files: `src/commerce/models.py`, `schemas.py`, a new revision.
2. **Services** in `src/commerce/service.py`, tests in `tests/test_ledger_corrections.py`:
   - `cancel_order(db, db_order, admin="", reason=None) -> Order` for OPEN, PENDING, PAID (replaces `cancel_paid_order`)
   - `reverse_payment(db, db_payment, admin, reason) -> Payment`
   - `add_manual_transaction(db, db_user, data, admin) -> Transaction` (`ADJUSTMENT` either sign, `BONUS` above 0)
   - `get_order_refund` uses the net of all rows of the order
   - refuse: paying an order without a plan, a discount outside 0..price, changing a CANCELED payment
   - remove `remove_order`, `remove_payment`, `remove_transaction`
3. **Routes.** `POST /orders/{id}/cancel {reason}`, `GET /orders/{id}/cancel-preview`, `POST /payments/{id}/reverse {reason}`, `GET /payments/{id}/reverse-preview`, `POST /transactions/` for manual rows only. No DELETE on the three. Deleting a customer, plan, bank account or service account with history answers 409.
4. **Daily check** in `src/jobs/ledger_jobs.py`: balances that differ, and PAID orders without a plan. Reports, never writes.
5. **Panel.** Cancel and Reverse in the lists, one shared window with amount, balance before and after, and reason; adjustment form; no Delete.
6. **Verify.** Full backend tests, panel tests, `CI=true yarn build`, security review.

## Added by the security review

- `order.delivery_started_at`: the order job marks an order before it touches the account, and a cancel refuses for 5 minutes after that. Without it, a cancel during a delivery gave the customer both the service and the refund.
- The price of a paid order no longer changes when it is completed.
