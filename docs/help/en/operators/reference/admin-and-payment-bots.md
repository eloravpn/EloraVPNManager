# Admin commands and notices

What you, as the admin, can do and receive in Telegram. Only the person in **Telgeram Admin ID** has these rights.

There are two bots. The customer bot also has a few admin tools. The payment bot is only for you.

## In the customer bot

Send `/admin` to open four reports:

| Report | What it shows |
|---|---|
| **Account Usage Reports** | The number of active accounts, and the traffic of the last 24 hours, week and month |
| **Account Usage Detail** | The traffic of the last 24 hours, hour by hour |
| **Orders Reports** | The number of paid and completed orders of the last 24 hours, week and month |
| **Transaction Reports** | Payments, orders, bonuses and corrections in Toman, for the same times and in total |

**Look up a customer.** Forward a message of the customer to the bot. It answers with the balance, the orders, the last purchase and the active accounts. If the customer hides their identity on forwarded messages, the bot cannot say who it is.

**Approve a message.** A notification with **Approve** off waits, and the bot does not tell you. On the **Notifications** page, choose **Edit** in its ⋮ menu, turn **Approve** on and save.

## In the payment bot

| Command | What it does |
|---|---|
| `/start`, `/admin` | Opens the menu |
| `/pending` | Shows the 10 newest open top-ups |
| `/help` | Lists the commands |
| `/cancel` | Leaves the step you are in |

## Notices you receive

| Notice | Bot | When |
|---|---|---|
| A new top-up with its receipt | Payment | At once |
| Top-ups that waited more than 3 hours | Payment | Checked every 6 hours |
| The customer canceled a request | Payment | At once |
| The card of a top-up was not delivered | Customer | At once. Decide it in the panel |
| New order, new free test, or a free test that failed | Customer | At once |
| An order waits for room in a zone | Customer | Once for each order |
| Error in an order | Customer | On every try, until you fix it |
| A copy of a customer's message, for example when a service ends or the balance changes | Customer | After the customer got it, without sound |
| The channel check fails | Customer | At most every 10 minutes. Customers who must join the channel are blocked until you fix it |
| A balance does not match its transactions, or a paid order has no plan | Customer | Once a day, only when there is something to say |

## Rules and limits

- There is one admin. The bots have no second admin and no lower rights.
- Press Start in both bots. Telegram does not let a bot write first.
- A change of the admin ID or of a token works after a restart.
- In **Account Usage Reports**, the line about test accounts counts the test accounts that are off, not the active ones.

## Related pages

- [Use the payment bot](../how-to/use-the-payment-bot.md)
- [Verify a top-up](../how-to/verify-a-top-up.md)
- [Help a customer](../how-to/help-a-customer.md)
- [Notifications](notifications.md)
