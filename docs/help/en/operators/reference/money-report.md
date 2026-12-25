# Money Report

The **Money Report** page adds up all balance changes in a period. It opens with the last 30 days. Choose **From** and **To (included)** and press **Show** for another period.

## In this period

| Row | Meaning |
|---|---|
| **Received** | Payments that were added, with one row for each bank account under it |
| **Sales** | What was charged for orders. It is a minus number, because a sale takes from the balance |
| **Refunds of orders** | What went back to balances for canceled and refunded orders |
| **Bonuses** | Top-up bonuses, invite rewards and gifts |
| **Adjustments** | Corrections by hand |
| **Total change** | All of these together |

**Discounts given on orders** is shown apart, because a discount never moves money.

## Balances

- **All balances together** shows the sum of all customer balances at the start and at the end of the period.
- **Customers have (credit)** is money customers can still spend.
- **Customers owe (debt)** is the sum of all balances below zero.
- **Transactions of deleted customers** appears only if there are any.

## Statement of one customer

The statement lists every change of one customer's balance, with the balance after each one. Open it with **Statement** on the **Users** page, from the order details page, or from a warning in this report. **Export CSV** saves it as a file for Excel.

A dash under **By** means that the customer, the system, or an admin from before names were stored made the change.

## Rules and limits

- An amount counts on the day it was booked in the panel, not on the day the customer paid.
- A reversed payment lowers **Received** on the day of the reversal. The day it was first booked stays as it was.
- Days are Tehran days for every admin, so everyone sees the same totals. The times in the statement follow the time zone in your profile.
- A warning at the top means that a balance does not match the transactions of that customer. The report uses the transactions. Open the statement to see the difference.
- The report shows what moved on balances. It does not know your costs, so it does not show profit.

## Related pages

- [Transactions](transactions.md)
- [Users](users.md)
- [Customers, orders and money](../concepts/customers-orders-and-money.md)
