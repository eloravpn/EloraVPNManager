# Admin commands and notices

What admins can do and receive in Telegram. You have these rights after you [link your Telegram](../how-to/link-telegram.md) to your admin login.

There are two bots. The customer bot also has a few admin tools. The payment bot is only for admins.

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

Each admin chooses the groups they get under **Bot alerts** in their profile.

| Notice | Bot | Group | When |
|---|---|---|---|
| A new top-up with its receipt | Payment | **Payment receipts** | At once |
| Top-ups that waited more than 3 hours | Payment | **Payment receipts** | Checked every 6 hours |
| The customer canceled a request | Payment | **Payment receipts** | At once |
| The card of a top-up reached no admin | Customer | **System problems** | At once. Decide it in the panel |
| New order or new free test | Customer | **Customer messages** | At once |
| A copy of a customer's message, for example when a service ends or the balance changes | Customer | **Customer messages** | After the customer got it, without sound |
| A free test that failed | Customer | **System problems** | At once |
| An order waits for room in a zone | Customer | **System problems** | Once for each order |
| Error in an order | Customer | **System problems** | On every try, until you fix it |
| The channel check fails | Customer | **System problems** | At most every 10 minutes. Customers who must join the channel are blocked until you fix it |
| A balance does not match its transactions, or a paid order has no plan | Customer | **System problems** | Once a day, only when there is something to say |
| An admin's Telegram was linked or unlinked | Customer | Always sent | At once, to the old account, the new one and every linked owner |

## Rules and limits

- Several admins can use the bots. The first decision on a request counts.
- Admins and owners have the same rights in the bots, with one difference: only owners can turn a bank account on or off or change its bonus.
- If no admin wants **Payment receipts** or **System problems**, the linked owners get them anyway. **Customer messages** are different: if nobody wants them, nobody gets them.
- If no admin has linked a Telegram account, nobody gets any notice.
- Press Start in both bots. Telegram does not let a bot write first.
- A change of a token works after a restart. A linked account, a new role or a disabled admin counts at once.
- In **Account Usage Reports**, the line about test accounts counts the test accounts that are off, not the active ones.

## Related pages

- [Use the payment bot](../how-to/use-the-payment-bot.md)
- [Use your profile](../how-to/my-profile.md)
- [Verify a top-up](../how-to/verify-a-top-up.md)
- [Help a customer](../how-to/help-a-customer.md)
- [Notifications](notifications.md)
