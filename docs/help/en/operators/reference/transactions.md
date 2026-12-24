# Transactions

A transaction is one change of a customer's balance. The **Transactions** page is the full list, and the place to correct a balance by hand.

## Columns and filters

| Column | Meaning |
|---|---|
| **User** | The customer |
| **Type** | See the next table |
| **Amount (Toman)** | Plus adds to the balance, minus takes from it |
| **Order** | The order behind the change, if any |
| **Created** | When it was booked |

| Type | When it is made |
|---|---|
| **Payment** | A payment was added |
| **Order** | An order was charged (minus), or canceled or refunded (plus) |
| **Bonus** | A top-up bonus, an invite reward or a gift you added |
| **Adjustment** | A correction by hand, or a reversed payment |

The search box looks at the IDs and the text. The **Filters** icon has the customer, **Order ID**, **Payment ID** and the dates.

## Actions

**New transaction** at the top of the page adds a correction or a gift. The other actions are in the ⋮ menu at the end of each row.

- **Info** shows the text the customer received, your reason and who booked it.
- **Cancel order** and **Reverse payment** are the same actions as on the **Orders** and **Payments** pages.
- **Adjust** opens a new transaction with the opposite amount. It is offered for rows without an order or payment.

## Fields of a new transaction

| Field | Meaning |
|---|---|
| **Customer** | Whose balance changes |
| **Type** | **Adjustment: add to the balance**, **Adjustment: take from the balance** or **Bonus** |
| **Amount** | A whole number above zero, in Toman |
| **Reason (the customer sees it)** | 3 to 300 characters |

Before you save, the form shows the balance now, the change and the balance after it.

## Rules and limits

- A transaction can never be edited or deleted. Add an opposite one instead.
- The customer gets a message with your reason for every manual change.
- Taking more than the balance is allowed. The customer then owes you the difference, and the form warns you.
- Pressing **Save** twice books the change only once.

## Related pages

- [Money Report](money-report.md)
- [Correct or refund](../how-to/correct-or-refund.md)
- [Customers, orders and money](../concepts/customers-orders-and-money.md)
