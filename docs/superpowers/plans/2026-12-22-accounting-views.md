# Accounting views (phase 3) Implementation Plan

**Goal:** The owner can see where the money came from and went, for one customer or for a period, and the figures always add up.

**Architecture:** Everything is read from `transaction`. One small module, `src/commerce/reports.py`, holds the statement, the money report and the rule for reversal rows. Nothing here changes money.

**Spec:** [review, phase 3](../specs/2026-12-22-orders-payments-accounting-review.md#phase-3-accounting-views). Fixes P-02, P-03, P-05 to P-07.

## Global constraints

- Python 3.9, Pydantic v1, SQLAlchemy 2.0; one new Alembic revision after `d4e8a2c6f0b3`.
- Dates are stored as naive UTC. A period includes its start and excludes its end, so two periods next to each other miss nothing and count nothing twice.
- Security review before merge. Backend and panel ship together.

## Rules

**Each transaction is in exactly one line of the report**

| Line | Transactions |
|---|---|
| Received, per bank account | PAYMENT, and the rows that reversed one |
| Bonuses | BONUS, and the rows that reversed one |
| Sales | ORDER below 0 |
| Refunds | ORDER above 0 |
| Adjustments | the other ADJUSTMENT rows |

- A reversal counts on the day it was made. The report of an earlier period never changes, and a period can be below 0.
- **Discounts** are not transactions. They are shown beside the sum: what was taken off the orders charged in the period, plus free orders created in it. A free order paid or canceled later can still change this one figure.
- **Debt and credit** are per customer, from the transactions up to the end of the period.
- **Old differences:** a balance that does not match its transactions is shown as a difference, never hidden or corrected.
- **Total spent:** PAID and COMPLETED orders, price after discount and refunds, never below 0 for one order. One expression, used by the discount rules and the customer list.
- **Verified by** is written when an admin turns verification on, or marks the payment paid with it on, kept when it is repeated, and cleared when it is turned off. Editing or canceling does not count. Payments verified before this stay without a name.

## Review focus

- The lines add up to the sum of the transactions, also with a reversal in a later period.
- Opening + movements = closing for every customer, and closing is the opening of the next period.
- A customer's name or a reason cannot become a formula in the exported file.
- A date with a time zone gives the same rows on PostgreSQL whatever its session time zone is.

## Tasks

1. **Data.** `payment.verified_by`, `payment.verified_at`; fill `transaction.payment_account_id` from the payment. Check up, down and up on real PostgreSQL.
2. **Ledger.** `create_transaction` stores the bank account of its payment. Every path that sets `verify` stores who and when.
3. **Reports** in `src/commerce/reports.py`, tests in `tests/test_accounting_views.py`:
   - `booked_as()`: the type a row counts as
   - `get_statement(db, db_user, start, end)`, `get_money_report(db, start, end)`; a top-up approved in the bot shows the admin's Telegram ID, taken from its payment
   - `spent_amount()` in `src/discount/rules.py`, used by `purchase_stats` and `src/users/service.py`
4. **Routes.** `GET /users/{id}/statement`, `GET /reports/money`; `order_id`, `payment_id`, `start_date`, `end_date` on `GET /transactions/`. A payment's filter also finds the rows that reversed it.
5. **Bot.** Adjustments get a line in the transaction report.
6. **Panel.** Pages "Money Report" and "Statement" (opened from the customer list, with CSV export), the new filters on Transactions, who verified on Payments, and the same "total spent" in `customerStats.js`.
7. **Verify.** Full backend tests, panel tests, `CI=true` build, PostgreSQL, browser check, security review.

## Security review

No way was found to change money, see data without signing in, or make a formula in the exported file. Fixed after the review:

- A payment booked while a statement was read could look like a missing amount.
- An old copy of a payment could store the wrong verifier, or the bank account it had before.
- Editing or canceling a payment stored the admin as its verifier.
- A period that ends before it starts is refused.
