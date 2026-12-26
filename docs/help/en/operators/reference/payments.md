# Payments

A payment is money a customer sent you. A paid payment adds its amount to the balance of the customer. The **Payments** page also shows the top-up requests that come from the bot.

## Columns and filters

| Column | Meaning |
|---|---|
| **User** | The customer |
| **Amount (Toman)** | The amount. A bot request that is still waiting shows the customer's own amount with **Submitted** under it |
| **Order** | The order the payment is linked to, if any |
| **Bank account** | The account that received the money |
| **Status** | The status, and under it the method |
| **Verified by** | Who approved or rejected the payment, for example **Approved by sara**. If that is not known, who marked it as verified, and when |
| **Paid** | The payment date, and under it when the row last changed |

The tabs are **Pending**, **Canceled** and **Paid**. The search box finds a payment by its ID only. The **Filters** icon has the method, the verification, the bank account, the customer and the payment date.

## Actions

At the top of the page:

- **New payment** records money from a customer without paying an order.
- **New order with payment** opens the order form with the payment part switched on.

In the ⋮ menu at the end of each row:

- **Mark verified** saves your name as the one who checked the bank account. The first name stays.
- **Remove verification** deletes that name and time.
- **Edit** opens the payment. Only a pending one can be changed.
- **Reverse payment** undoes a paid payment.

Verification is a note for you. It never changes the status or the balance.

## Fields of a new payment

| Field | Meaning |
|---|---|
| **Select User** | The customer |
| **Linked Order (optional)** | Links the payment to an order and fills in its price. It does not pay the order |
| **Amount** | The amount in Toman |
| **Payment Discount (%)** | Lowers the recorded amount by this percentage. The lower amount is what the balance gets |
| **Payment Account** | The bank account that received the money |
| **Paid Date**, **Method** | When and how the customer paid. Methods: **Money order**, **Online**, **Cryptocurrencies** |
| **Payment Status** | **Paid** adds the money at once. **Pending** adds nothing until you change it to paid |
| **Verified** | You already checked that the money arrived |

The method is only a label. Choosing **Online** does not start an online payment.

## Rules and limits

- A paid or canceled payment cannot be edited or deleted. To undo a paid one, reverse it.
- Reversing takes the amount and its top-up bonus off the balance, which may go below zero. The status becomes **Canceled**. An order bought with that money stays as it is.
- After a reversal, **Verified by** still shows who approved the payment, for example **Approved by sara**, with **Reversed** under it. To see who reversed it, open **Info** on the row that took the money back, on the **Transactions** page.
- When a payment is added or reversed, the customer gets a message. The reason you write for a reversal is in it.
- To pay an open order, use **Take payment** on the **Orders** page, not this page.
- A payment recorded here gets no top-up bonus. Only requests from the bot do.

## Related pages

- [Verify a top-up](../how-to/verify-a-top-up.md)
- [Correct or refund](../how-to/correct-or-refund.md)
- [Transactions](transactions.md)
- [Settings](settings.md)
