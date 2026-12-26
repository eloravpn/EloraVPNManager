# Activity Log

See what customers, admins and Elora itself did: purchases, top-ups, changes in the panel, automatic work and every use of the customer bot. Open **Activity Log** in the menu of the panel. Only owners see it.

The log starts empty. It holds what happened after the version that added it was installed, and nothing older.

## Fields and columns

The list shows the newest entries first, 50 at a time. Times are in the time zone of [your profile](../how-to/my-profile.md).

| Column | What it shows |
|---|---|
| **Time** | When it happened |
| **Customer** | The customer it is about, with the name they had at that moment. A Telegram number means that the person is not registered. |
| **Event** | What happened. **Refused** means that the customer was turned down, for example because the balance was too low. **Failed** means that something went wrong. |
| **Details** | A short description |
| **By** | Who did it: **Customer**, the username of an admin, or **System** for automatic work |

There are three tabs:

| Tab | What it contains |
|---|---|
| **Business events** | Orders, payments, top-ups, balances, customers, accounts, discounts, messages, services, bank accounts, servers, settings and sign-ins to the panel |
| **Bot activity** | Every message and every button press in the customer bot |
| **All** | Both |

## Actions

- **Search.** Type one or more words. An entry is found when each of your words is the start of a word in its description, its reason, or the name or Telegram username of the customer. Persian and English digits count as the same, and so do the Persian and Arabic forms of a letter. Write an amount with or without commas.
- **Customer** and **Event.** Choose one of each to see only those entries.
- **Filters.** Choose who did it, the result, an order, payment or account number, and the first and last day (days of Tehran). Press **Apply filters**. **Clear filters** removes them again.
- **Open an entry.** Click a row. You see all its fields and, for an edit, the values before and after.
- **Load older.** Shows the next 50 entries. The button disappears when there are no more.
- **Choose how long entries are kept.** Open **Settings**, then the **Activity Log** tab. Change the numbers and press **Save**. No restart is needed.

| Setting | Default | What it means |
|---|---|---|
| **Keep bot activity (days)** | 90 | Older entries of the customer bot are deleted |
| **Keep business events (days)** | 730 | Older business events are deleted |

Both settings take a number from 7 to 3650. 0 keeps the entries forever.

## Rules and limits

- Without a first or last day, the list goes back 30 days. When you search by an order, payment or account number, it covers all dates.
- Old entries are deleted every night at 03:30, Tehran time. They cannot be restored. When something was deleted, the log has an entry that says how many.
- Entries cannot be changed or deleted by hand.
- The log never holds passwords, card numbers, connection links, receipts, or the text a customer typed. For such fields it only says that they changed.
- Switching links to x-ui adds one entry for each link, also when you switch all links of a host at once.
- Saving a host adds one entry for the host, and one for each inbound that was added, edited or removed. Turning accounts off on a server has its own entry when it is done.
- New admins, changed roles and passwords, and Telegram links are not here. They are in the **Activity** tab of [Admins](../how-to/manage-admins.md).
- An amount appears only when the customer's balance changed.

Copies of customer messages, and notices of successful free tests, no longer come to the Telegram of admins. These still do, because somebody may have to act. Each admin chooses in [their profile](../how-to/my-profile.md) which alerts they get:

- a new top-up to decide, and a top-up that the customer canceled
- top-ups that have waited too long, and a top-up whose card could not be sent
- an order that could not be delivered, or that waits for room on a server
- a free test that could not be created
- balances that do not match the transactions
- a failed check of the channel membership at the entrance of the bot

## Related pages

- [Manage admins](../how-to/manage-admins.md): who may sign in, and what they changed about other admins.
- [Verify a top-up](../how-to/verify-a-top-up.md): decide on a receipt. The decision is then in the log.
