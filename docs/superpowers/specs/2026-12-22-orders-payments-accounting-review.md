# Orders, payments and accounting review: findings and phased plan

Date: 2026-12-22. Status: proposal, nothing built.
Reviewed at commit `e1a856c`. Phases are tracked in [`docs/ROADMAP.md`](../../ROADMAP.md).

Marks: **[owner]** = asked for by the owner. **[call]** = my proposal, open to correction. Everything is a **[call]** unless marked.

## 1. Intent

Make orders, payments and transactions in the panel complete, consistent and correct as accounting.

**[owner]**
- Cancelling an order and taking a full payment must work completely.
- A transaction is never deleted. It is corrected by an adjustment record that changes the customer's balance.
- No record disappears without the customer being told.

**Main conclusion:** one order or payment cannot be charged or credited twice, even by two requests at once. What is missing is everything after that: there is no proper way to undo or correct, so Delete is used, and Delete breaks the books. The panel also offers several choices that the server refuses or silently ignores.

**The rule for the whole plan:** a row that moved money is never edited or deleted. It is undone by a new row that points at it, with a reason, the admin's name and a customer notice. A customer's balance always equals the sum of their transactions.

## 2. Scope

**In:** the panel's Orders, Payments and Transactions pages, their API, deleting a customer, plan or bank account that has financial history, and the money reports.

**Out**
- Online payment (dropped by the owner), automatic bank verification, tax and invoices.
- Automatic refund when servers are full (owner decision: the order waits).
- Sending money back to a customer's bank. A refund goes to the balance.

**Works today, do not rebuild**
- Cancelling a PAID order with a refund and a customer message: `POST /orders/{id}/cancel`, released since v1.21.0. In the panel it is only a button inside the Edit window.
- Payment + order in one commit (`create_payment_with_order`).
- Balance changes in one SQL update, and status claims that stop double payment and double refund.
- Bot top-ups approved in the panel get the same bonus and message as in the bot.

## 3. How this was checked

- **R (reproduced):** the real API routes and the real order job, run by a throwaway script on in-memory SQLite.
- **C (read in code):** not run. Reproduce with a failing test before fixing.
- All 1,120 existing backend tests pass, so none of these problems is covered by a test.
- **Not checked:** the panel in a browser, PostgreSQL, and production data. How often each problem happens is unknown; section 8 has queries to find out.

Severity: **High** = money or records are wrong, or the customer paid and got nothing. **Medium** = a job cannot be done, or a report misleads. **Low** = polish.

## 4. Findings

### Deleting and correcting (A)

| ID | Problem | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| A-01 | Deleting a PAID order gives no refund. The order is gone, the charge stays with no link to it, and the customer is not told. | R | `src/commerce/service.py:653` | High | 1 |
| A-02 | Deleting a PAID payment leaves its credit on the balance, with no payment behind it. | R | `src/commerce/service.py:1240` | High | 1 |
| A-03 | Deleting a transaction changes the balance with no trace and no message. Its payment still says PAID. | R | `src/commerce/service.py:213` | High | 1 |
| A-04 | Deleting a customer keeps their orders, payments and transactions but detaches them, and their balance vanishes. If they had a PAID order, the order job fails on it at every run and alerts the admin each time. | R | `src/users/service.py:383`, `src/jobs/order_jobs.py:121` | High | 1 |
| A-05 | Deleting a plan detaches PAID orders from it. The order job then skips them forever. | R | `src/commerce/service.py:361` | High | 1 |
| A-06 | Deleting a bank account removes it from all its past payments and transactions. | R | `src/commerce/service.py:1413` | High | 1 |
| A-07 | The only manual transaction type is BONUS, so corrections are counted as bonuses. The API accepts a negative BONUS and a zero PAYMENT. | R | `panel/src/components/variables/index.js:49` | High | 1 |
| A-08 | A transaction does not record who created it. An order cancel writes the admin only to the log file, with no reason. | C | `src/commerce/models.py`, `src/commerce/service.py:548` | High | 1 |
| A-09 | A PAID payment with a wrong amount or customer cannot be corrected or cancelled. Delete is the only tool, and it does A-02. | R | `src/commerce/service.py:1318` | High | 1 |
| A-10 | The refund ignores money already given back: charge 100, return 100 by a transaction linked to the order, cancel, and the customer gets 100 again. API only today, because the panel never links a manual transaction to an order. Adjustments would make it easy to hit. | R | `src/commerce/service.py:538` | High | 1 |
| A-11 | Deleting a service account that holds a reserve leaves its PAID order with no account (R). The order job would then create a new service instead of renewing (C). | R / C | `src/accounts/service.py:369` | Medium | 1 |

### Order lifecycle (O)

| ID | Problem | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| O-01 | "Payment + Order" without choosing a plan takes the money and never delivers. The job skips the order at every run, without telling anyone. | R | `src/jobs/order_jobs.py:229` | High | 1 |
| O-02 | Extra discount has no limits: 250 off a price of 100 is accepted, and −50 charges the customer 150. | R | `src/commerce/service.py:406` | High | 1 |
| O-03 | No way to take full payment for an OPEN order. A payment of the full amount linked to it credits the balance and the order stays OPEN. | R | `src/commerce/service.py:941` | High | 2 |
| O-04 | "Allow negative balance" is ignored when paying an existing order: always refused for low balance. | R | `src/commerce/service.py:525` | High | 2 |
| O-05 | The discount fields are ignored when paying an existing order. "Add to Discount" therefore does nothing there. | R | `src/commerce/service.py:493` | Medium | 2 |
| O-06 | Changing the plan of an OPEN order charges the new price but keeps the old plan on the order. | R | `src/commerce/service.py:493` | High | 2 |
| O-07 | An OPEN order cannot be edited and stay OPEN: it counts itself and is refused with "There are 1 open orders". The PENDING check is written the same way (C). | R | `src/commerce/service.py:885` | Medium | 2 |
| O-08 | Setting a PAID order to COMPLETED by hand can change its price without any transaction, and tells the customer it is done even when no service was created. | R | `src/commerce/service.py:493` | High | 2 |
| O-09 | An OPEN order can only be cancelled through the status list, and the customer is not told. | R | `src/commerce/service.py:493` | Medium | 1 |
| O-10 | A COMPLETED order cannot be refunded, in full or in part. | R | `src/commerce/service.py:548` | Medium | 2 |
| O-11 | A discount code used on a cancelled order stays used, and still counts in the offer's results. | C | `src/discount/service.py`, `claim` | Medium | 2 |
| O-12 | Creating an order without a plan on the Orders page fails: 422 when the field was never touched, 500 when it was cleared. | R (API) | `src/commerce/router.py:77` | Medium | 2 |

### Payments and accounting (P)

| ID | Problem | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| P-01 | A CANCELED payment can be set to PAID and credits the balance. The top-up design says both states are final. | R | `src/commerce/service.py:1318` | High | 1 |
| P-02 | A standalone payment does not store the bank account on its transaction; the other two ways do. Totals per bank account from transactions are too low. | R | `src/commerce/service.py:129` | Medium | 3 |
| P-03 | "Total spent" includes OPEN and PENDING orders nobody paid for: 100 spent, 0 paid. The discount rules use the right definition. | R | `src/users/service.py:28,160` | Medium | 3 |
| P-04 | Nothing compares balances with the sum of transactions. | C | — | High | 1 |
| P-05 | The panel has no money report: income per bank account, sales, discounts, bonuses, refunds, customer debt and credit. The bot shows three totals only. | C | `panel/src/pages/dashboard` | Medium | 3 |
| P-06 | No statement per customer with a running balance, and no way to filter transactions by date, or by order from the panel. No export. | C | `src/commerce/router.py`, `get_transactions` | Medium | 3 |
| P-07 | Verifying a payment does not record who did it or when. | C | `src/commerce/service.py:1233` | Low | 3 |

### Panel (U)

| ID | Problem | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| U-01 | A PAID payment opens as editable and fails on save. A CANCELED one is locked. The lock tests for COMPLETED, which payments do not have. | C | `panel/src/pages/payments/add_edit/AddEdit.js:92` | Medium | 2 |
| U-02 | The status list offers every status, including those the server always refuses. | C | `panel/src/pages/orders/add_edit/AddEdit.js:339` | Medium | 2 |
| U-03 | When editing an order the price summary is wrong: the discount is missing from the row, so "Total Price" shows 0 and the low-balance question never appears. | C | `panel/src/pages/orders/add_edit/AddEdit.js` | Medium | 2 |
| U-04 | "Add to Discount" replaces a discount already typed instead of adding to it. | C | `panel/src/pages/orders/add_edit/AddEdit.js:413` | Medium | 2 |
| U-05 | Cancel and refund is hidden inside Edit, and uses a browser pop-up that does not show the amount. | C | `panel/src/pages/orders/add_edit/AddEdit.js:142` | Medium | 1 |
| U-06 | Two forms create orders, with different discount rules and fields. A third (`payments/add_edit_v2`) is not used. | C | `panel/src/pages/` | Medium | 4 |
| U-07 | No order details view that brings together the order, its payments, transactions, service and discount code. The three pages do not link to each other. | C | `panel/src/pages/` | Medium | 4 |
| U-08 | The Orders list has no paid amount, search finds only IDs, and PENDING has the same green as COMPLETED. | C | `panel/src/pages/orders/columns.js` | Low | 4 |

## 5. How correcting will work

**Three actions replace Delete**

| The admin wants to | Action | What happens |
|---|---|---|
| Undo an order | Cancel order | Order becomes CANCELED. What was really charged returns to the balance. |
| Undo a payment | Reverse payment | Payment becomes CANCELED. Its credit **and its top-up bonus** are taken back. |
| Fix a balance for any other reason | Adjustment | One new transaction, plus or minus, not linked to an order or payment. |

- An adjustment goes **both ways**: undoing a charge credits the customer, undoing a payment debits them.
- A transaction that belongs to an order or a payment has no adjustment button of its own. It offers "Cancel order" or "Reverse payment", so the order or payment can never disagree with the books.
- Each action needs a reason, stores the admin's name, and sends the customer one message with the amount, the reason and the new balance.
- The confirmation shows the balance before and after.
- To fix a wrong amount: reverse the payment, then enter the right one.
- Reversing the payment of an order that was already bought does not cancel the order. The confirmation says so and shows the debt it leaves.

**Data**
- `transactiontype` gets `adjustment`. It is a PostgreSQL enum that stores lowercase names, so it needs a new revision; `c639b45954ac` shows how this repo does it.
- `transaction` gets `created_by`, `reason` and `reverses_transaction_id`, which is **unique**: a second click cannot reverse twice.
- Reversal rows leave `payment_id` empty and use `reverses_transaction_id`. The existing unique index on (`payment_id`, `type`) allows only one adjustment per payment, and a top-up with a bonus needs two.
- `order` gets `canceled_by` and `cancel_reason`.
- `reverses_transaction_id` is only for undoing a whole row. A part refund (phase 2) is linked by `order_id` instead, and can never exceed what is still charged on the order.
- A free adjustment has no such key, so the panel sends a one-time request ID with it, stored as unique, and a repeat is refused.
- Reversal rows copy the bank account of the payment, so totals per bank account stay right.
- Old BONUS rows are not relabelled. Nothing in the data proves which were corrections.

**Alternatives considered**

| Way | Trade-off |
|---|---|
| **A. Reversal rows in today's table (picked)** | Small change, keeps history, all current screens keep working. |
| B. Hide deleted rows with a "deleted" flag | Quick, but the balance still changes without an entry, which is what the owner asked to stop. |
| C. Full double-entry bookkeeping | Strongest, but a rewrite of every money path for one currency and one kind of balance. Not worth it now. |

## 6. Phases

Each phase ships alone, as small PRs, with a security review.

### Phase 1: The books cannot be broken

Fixes: A-01 to A-11, O-01, O-02, O-09, P-01, P-04, U-05.

1. Adjustment and "Reverse payment", as in section 5, in the API and the panel.
2. Remove Delete for orders, payments and transactions, in the panel **and** the API. It ships together with item 1, so admins are never without a tool. Instead of deleting an order, the admin uses **Cancel order**, now its own action in the list for OPEN, PENDING and PAID: it shows the refund, asks for a reason and tells the customer.
3. A customer, plan or bank account with financial history cannot be deleted, nor can a service account with a paid reserve. The refusal says what to do instead: disable it, or cancel the reserve. One without history can still be deleted.
4. The refund is the net of everything booked on the order.
5. An order without a plan cannot be paid, on both forms, unless the owner chooses otherwise (section 9). PAID orders already waiting this way are listed for the admin to complete or cancel.
6. A discount is between 0 and the price. A manual transaction is never 0.
7. CANCELED payments are final.
8. A daily read-only check compares each balance with its transactions and reports any difference to the admin. It never corrects by itself.

Accept when:
- No API call removes an order, payment or transaction.
- Reversing a 200,000 top-up with a 20,000 bonus takes 220,000 once, even when clicked twice, with one customer message.
- Any credit already booked on an order is subtracted from its refund. An adjustment not linked to the order cannot be detected, so the cancel window shows the customer's recent adjustments.
- Cancelling an order in any of the three states sends exactly one message.
- After every action in the tests, balance equals the sum of transactions.

### Phase 2: Complete order handling

Fixes: O-03 to O-08, O-10 to O-12, U-01 to U-04.

1. **Take payment** on an OPEN or PENDING order. It shows price, balance and what is missing, then offers: pay from balance, record a payment for the missing amount, or allow debt. Payment, charge and PAID status are saved together.
2. **Refund a COMPLETED order**, in full or in part, following the owner's answer in section 9.
3. Status is no longer a free list. The panel shows only the actions that are allowed now (U-02).
4. Editing works for OPEN and PENDING orders, including plan, discount and staying OPEN, with a correct price summary (U-03). "Add to Discount" adds to the discount already typed (U-04). After payment, price and plan are fixed.
5. COMPLETED by hand needs a linked service, and cannot change the price.
6. Cancelling an order gives its discount code back, unless the code has ended.
7. PAID and CANCELED payments open read-only, with Reverse payment on PAID ones (U-01).
8. The Orders page handles an empty plan with a clear message, or accepts it, following the owner's answer on custom orders (O-12).

Accept when:
- An OPEN order of 100 with a balance of 40 is paid by one action that records a payment of 60. The balance ends at 0.
- If any part fails, nothing is saved.
- Every action the panel shows is accepted by the server for that status.
- Two part refunds of one order work, and together never exceed what was charged.

### Phase 3: Accounting views

Fixes: P-02, P-03, P-05 to P-07.

1. Customer statement: date, type, reason, plus, minus, running balance and who did it. With export to CSV.
2. Money report for a period: received per bank account, sales, discounts, bonuses, refunds, adjustments, total customer debt and total customer credit.
3. Every payment transaction stores its bank account. Old rows are filled from their payment.
4. "Total spent" uses the same definition as the discount rules, everywhere.
5. Date, order and payment filters on transactions.
6. Verification stores who and when.
7. Adjustments get their own line in the bot's transaction report. Reversed payments and bonuses leave the payment and bonus totals there, and the customer's bonus total in the panel.

Accept when: the report for a period equals the sum of its transactions, and opening balance + movements = closing balance for every customer.

### Phase 4: One consistent panel

Fixes: U-06 to U-08.

1. One form for creating an order, used from Orders, Payments and the customer's page. The unused form is removed.
2. An order details page with its payments, transactions, service, code and history, linked from all three lists.
3. Orders list: final price, paid amount, search by customer and service, and corrected colours.

Accept when: the same input gives the same price from every place an order can be created.

## 7. Constraints

- Versions, migration and test rules from `CLAUDE.md`.
- Every phase touches money: `backend-design:security-reviewer` before merge.
- Customer messages stay Persian. Names and reasons are escaped.
- Run query 1 of section 8 on production before phase 1, to know the starting point.

## 8. Checks to run on production first

Read-only.

```sql
-- 1. Customers whose balance does not match their transactions
SELECT u.id, u.balance, COALESCE(SUM(t.amount), 0) AS ledger
FROM "user" u LEFT JOIN "transaction" t ON t.user_id = u.id
GROUP BY u.id, u.balance
HAVING COALESCE(u.balance, 0) <> COALESCE(SUM(t.amount), 0);

-- 2. Paid orders that are not delivered automatically (O-01, A-05)
SELECT id, user_id, total, created_at FROM "order"
WHERE status = 'paid' AND service_id IS NULL;

-- 3. Transactions left behind by a deleted order, payment or customer.
--    Old automatic rows may also appear here.
SELECT id, user_id, type, amount, created_at FROM "transaction"
WHERE user_id IS NULL
   OR (type = 'order' AND order_id IS NULL)
   OR (type = 'payment' AND payment_id IS NULL);

-- 4. Paid payments whose transaction was deleted (A-03)
SELECT p.id, p.user_id, p.total, p.created_at FROM payment p
WHERE p.status = 'paid' AND p.total > 0
  AND NOT EXISTS (SELECT 1 FROM "transaction" t
                  WHERE t.payment_id = p.id AND t.type = 'payment');
```

Query 1 does not find A-01 to A-03: there the balance still matches, and the damage is in the links. Queries 3 and 4 find those.

The owner ran these on 2026-12-22. The results are kept outside this public repository.

## 9. Owner decisions

| # | Question | My default | Needed for |
|---|---|---|---|
| 1 | Refunding a COMPLETED order: what happens to the service? | The admin chooses the amount, and the service is turned off | Phase 2, item 2 |
| 2 | May a reversal push a balance below zero? | Yes, shown as debt before confirming | Phase 1 |
| 3 | Take back the top-up bonus when its payment is reversed? | Yes | Phase 1 |
| 4 | Take back an invite reward when the friend's order is refunded? | No. The admin can adjust by hand | Phase 2 |
| 5 | Give the discount code back after a cancel? | Yes, unless it has ended | Phase 2 |
| 6 | Customers with financial history: disable instead of delete? | Yes | Phase 1 |
| 7 | Orders without a plan (custom price, days and data): block them, or make the job deliver them? If you take the money and create these services by hand today, blocking would stop that. | Block | Phase 1 |
