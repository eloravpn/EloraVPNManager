# Customers, orders and money

Every customer has a balance in the panel, like a wallet. Payments fill it and orders spend it. Understanding this one idea explains most of the Sales pages.

## The four records

| Record | What it says |
|---|---|
| Customer | Who the person is, and the balance |
| Payment | Money arrived in one of your bank accounts |
| Order | The customer bought a plan |
| Transaction | The balance changed, by how much and why |

A payment and an order never touch each other directly. The payment adds to the balance, and then the order takes from it. That is why an order can be paid without any new payment, and why a payment linked to an order does not pay that order by itself.

## What changes the balance

| Event | Balance |
|---|---|
| A payment is approved or recorded as paid | Goes up |
| A top-up bonus, an invite reward or a gift | Goes up |
| An order becomes paid | Goes down |
| A paid order is canceled, or a delivered order is refunded | Goes up |
| A payment is reversed | Goes down |
| An adjustment by hand | Up or down |

Each of these adds at least one transaction. Transactions are never changed or deleted, so the list of transactions always explains the balance. If the two ever differ, the **Money Report** page shows a warning.

## Debt

A balance below zero is a debt. It happens only when an admin allows it on an order, takes money by hand, or reverses a payment that was already spent. In the bot a customer can only buy what the balance covers.

## An example with invented numbers

1. Sara sends 500,000 and an admin approves it. The balance is 500,000.
2. Sara buys a plan for 300,000. The order becomes paid, the balance is 200,000, and the service is delivered.
3. Sara buys the same plan again as a reserve, with a discount that lowers it to 200,000. The balance is 0 and the order waits.
4. Sara changes their mind and the reserve is canceled. The balance is 200,000 again.

The bank account received 500,000 only once. Everything after that moved inside the panel.

## Related pages

- [Orders](../reference/orders.md)
- [Payments](../reference/payments.md)
- [Transactions](../reference/transactions.md)
- [Money Report](../reference/money-report.md)
