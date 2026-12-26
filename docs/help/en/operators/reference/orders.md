# Orders

An order is one purchase: a new service, a renewal or a reserve. The **Orders** page shows every order, takes payment for it, and cancels it or gives its money back to the balance.

## Columns and filters

| Column | Meaning |
|---|---|
| **User** | The customer |
| **Account** | The account the order created or renews. Empty until a new account is made |
| **Service** | The plan that was bought |
| **Final price (Toman)** | The price after all discounts |
| **Paid (Toman)** | What was taken from the balance for this order and not given back |
| **Status** | See the next table |
| **Created** | When it was made, and under it when it last changed |

The tabs filter by status. The search box finds an order by its ID, customer, account or service. The **Filters** icon limits the list to one customer.

| Status | Meaning | What can follow |
|---|---|---|
| **Open**, **Pending** | Not paid yet | Edit, take payment, cancel |
| **Paid** | The price was taken from the balance. The order waits for delivery, or it is a reserve | Cancel, complete by hand |
| **Completed** | The service was delivered | Refund |
| **Canceled** | Closed. It never changes again | Nothing |

## Actions

**New order** at the top of the page creates an order for a customer. The other actions are in the ⋮ menu at the end of each row. An action is shown only when the status allows it.

- **Details** opens a page with the price, the payments, the transactions and the history of the order.
- **Take payment** records money for an unpaid order and marks it paid.
- **Complete by hand** marks a paid order as delivered. It does not create or renew anything.
- **Refund** returns money for a delivered order to the customer's balance, in full or in part. It normally turns the service off, also after a part refund. See the rules below.
- **Cancel order** closes an order that was not delivered and returns what was charged to the balance.
- **Edit** changes an unpaid order. Saving takes no money.

## Fields of a new order

| Field | Meaning |
|---|---|
| **Select User** | The customer |
| **Select Service** | The plan. It fixes the price, the days and the data size |
| **Account to renew (empty for a new one)** | Choose an account to renew it or to buy a reserve for it |
| **Fixed discount** | An amount in Toman, on top of the discount of the plan |
| **Discount percent** | A percentage of what is left after the fixed discount |
| **Order status** | **Open**, **Pending** or **Paid** |
| **Record a payment of this price now** | Also records the money you received. More fields appear for the bank account, date, method and status |
| **Allow this debt** | Shown when the balance is too low. Tick it to let the balance go below zero |

Without a plan you can type the price, days, IP limit and size yourself, but such an order cannot be paid. Choose a plan before you take payment.

## Rules and limits

- A customer can have only one unpaid order. While one is open or pending, you cannot create another unpaid one.
- Each account can have one paid order waiting, its reserve.
- A banned customer cannot get a new order, and unpaid orders of a banned customer cannot be paid.
- The total discount cannot be larger than the price.
- Paid orders are delivered automatically, by default every 60 seconds. An order waits while its account is still on, while the customer is banned, or while every zone of the plan is full.
- An order that is being delivered at this moment cannot be canceled. Try again after a few minutes.
- Canceling and refunding return money to the balance in the panel. Nothing is sent to the customer's bank card.
- A refund turns the service off. It stays as it is only if it is already off, or if a later order runs on it. If the account has a reserve, the reserve then starts. The order keeps the status **Completed**.
- To return money and keep the service on, use an adjustment on the **Transactions** page.
- Orders cannot be deleted.

## Related pages

- [Create, renew and complete an order](../how-to/create-renew-and-complete-an-order.md)
- [Correct or refund](../how-to/correct-or-refund.md)
- [Services](services.md)
