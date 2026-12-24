# Users

A user is one customer. The **Users** page shows every customer with their balance, accounts and spending. Customers are added by themselves when they start the bot, so you rarely add one by hand.

## Columns, tabs and filters

| Column | Meaning |
|---|---|
| **User** | The name, and under it the Telegram username or chat ID |
| **Referred by** | The customer who invited this one |
| **Balance** | The balance in Toman. Red means the customer owes money |
| **Accounts** | Working accounts / all accounts. Press it to open them |
| **Bonus** | All bonuses the customer got, without reversed ones. Under it, how many friends they invited |
| **Spent** | Paid and completed orders after discounts and refunds. Under it, the sum of all paid payments |
| **Enabled** | The **Enable** switch of the customer |
| **Joined** | When the customer was added |

The tabs are ready-made lists:

| Tab | Who is in it |
|---|---|
| **Active customers** | Has at least one working account: on, not expired and with traffic left |
| **In debt** | The balance is below zero |
| **Has balance** | The balance is above zero |
| **Referrers** | Invited at least one friend |
| **No accounts** | Has no account |
| **New (7 days)** | Joined in the last 7 days |
| **Disabled / banned** | Not enabled, or banned |

The search box finds a customer by name, username, phone number, chat ID or ID, and also by the title, client ID or UUID of one of their accounts. The **Filters** icon filters by **Status**, **Banned**, **Was invited by a friend**, **Invited by**, balance and the date they joined.

## Actions

**New user** at the top of the page adds a customer. The other actions are in the ⋮ menu of each row.

- **Edit** changes the fields below.
- **Manage Accounts** opens the **Accounts** page for this customer only.
- **Statement** lists every change of the balance.
- **New order** sells a plan to this customer.
- **Add Account** makes an account without an order. No money is taken.
- **Send Notification** sends one message to this customer in the bot.
- **Delete** removes a customer who never had an order, a payment or a transaction.

## Fields

| Field | Meaning |
|---|---|
| **First Name**, **Last Name** | The name shown in the panel |
| **Username** | The internal name. It must be unique, 3 to 32 characters, with only English letters, digits and single underscores between them |
| **Password** | Only when adding, at least 8 characters. Leave it empty: customers do not sign in with it |
| **Telegram Chat ID** | The number of the customer's chat with the bot. Without it the bot cannot send them messages. It must be unique |
| **Telegram Username** | The Telegram name without @. It must be unique |
| **Phonenumber** | The phone number. It must be unique |
| **Enable** | Off means the customer gets no campaigns. Their service and purchases do not stop |
| **Banned** | On means the services are turned off and the bot refuses the customer |
| **Force Join Channel** | On means the customer must join your channel before using the bot. It works only when a channel is set in the settings |

## Rules and limits

- To stop a customer, use **Banned**, not **Enable**.
- When you add a customer by hand, fill in the chat ID and the phone number. Two customers cannot share the same value, and this includes 0 and an empty phone number. The panel then says «User already exists».
- The balance cannot be edited here. Record a payment or use a transaction.
- A customer with orders, payments or transactions cannot be deleted. Deleting any other customer also deletes their accounts and cannot be undone.

## Related pages

- [Help a customer](../how-to/help-a-customer.md)
- [Accounts](accounts.md)
- [Transactions](transactions.md)
