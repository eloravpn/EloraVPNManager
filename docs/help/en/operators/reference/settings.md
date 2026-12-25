# Settings

The **Settings** page holds the setup of the panel, the bots, the bank accounts and the invites. It has five tabs.

After a change in **Basic**, **Telegram Bot** or **SSL**, press **Save** and then **Restart server**. The change works only after the restart. **Commerce** and **Invite Friends** work at once.

If you change more than one of these three tabs, reload the page in the browser after each **Save**. Otherwise the next **Save** puts the old values of the other tab back.

## Basic

| Field | Meaning |
|---|---|
| **Uvicorn host** | The address the server listens on. Normally `0.0.0.0` |
| **Uvicorn port** | The port of the panel. 80 and 443 are not accepted |
| **Custom Base URL** | Leave it empty. Fill it only when the panel must use another address for its data; it must end with `/api/` |
| **Subscription Base URL** | The start of every customer link. It must end with `/api/sub` |

If you change the port or the domain, links that customers already have still point to the old address. Keep the old address working, or ask customers to take the link again from the bot.

## Commerce

This tab lists the bank accounts that customers pay into. **New payment account** adds one.

| Field | Meaning |
|---|---|
| **User** | The customer record of the person who owns the account. Without it, a new account is refused with "User not found" |
| **Owner Name**, **Owner Family Name**, **Bank Name**, **Card Number** | Shown to the customer. The card number has 16 digits |
| **Account Number**, **Shaba Number** | Also shown to the customer, if filled. Fill both: a second account that leaves the same field empty is refused |
| **Minimum Payment for Bot** | Hides this account from customers whose paid payments together are less than this amount. 0 shows it to everyone |
| **Bonus Threshold (Toman)**, **Bonus Percent** | A top-up above the threshold gets this percent as a bonus. Empty means no bonus |
| **Min Amount per Payment** | The smallest top-up the bot accepts. 0 means no minimum |
| **Max Daily Transactions**, **Max Daily Amount** | Only a note for you. Elora does not stop payments above them |
| **Enable Account** | Off hides the account from the bot |
| **Payment Notice** | A text shown above the bank details |

Two accounts cannot have the same bank name, card number, account number or Shaba number. For two cards of one bank, write the names a little differently.

A bank account that has payments cannot be deleted. Turn it off instead.

## Telegram Bot

| Field | Meaning |
|---|---|
| **Telgeram API Token** | The token of the customer bot |
| **Telgeram Payment API Token** | The token of the payment bot. It must be a different bot |
| **Telgeram Admin ID** | Your numeric Telegram ID. Only this person can use the admin commands and decide payments in the bot |
| **Telgeram Admin User Name** | Your user name without `@`. Customers see it as support |
| **Telgeram Bot User Name** | The user name of the customer bot without `@`. Invite links and code links need it |
| **Telgeram Channel** | The user name of your channel without `@`. Customers can be asked to join it. The bot must be an admin there |
| **Telgeram Channel URL** | The link of the channel |
| Four help links | The posts of your channel that explain the connection on iPhone, Android, Windows and Mac |
| **Customer guide URL** | The address of a guide for customers. Empty means no button |
| **Test service ID** | The ID of the plan given as a free test. 0 means no free test |

All links must start with `https://`.

## Invite Friends

The rewards and the texts of the invites. The page on setting up Invite Friends explains each field.

## SSL

| Field | Meaning |
|---|---|
| **SSL Public Cert file path** | The full path of the certificate file on the server |
| **SSL Private Key file path** | The full path of the key file on the server |

If a file is missing or wrong, the panel starts without `https`. After you renew the certificate, restart the server.

After you turn on `https` and restart, the panel itself opens at `https://` too. Open it there and change **Subscription Base URL** in **Basic** so that it starts with `https://`. Save and restart again. Links with `http://` that customers already have stop working, so ask them to take the new link from the bot.

## Rules and limits

- A value saved here wins over the same value in the `.env` file. If the field here is empty, the value in the file is used.
- During a restart the panel and the bots stop for a few seconds.
- Timings, limits and the admin password are not on this page. They are in the `.env` file on the server.

## Related pages

- [First setup](../getting-started/first-setup.md)
- [Set up Invite Friends](../how-to/set-up-invite-friends.md)
- [Admin commands and notices](admin-and-payment-bots.md)
- [Automatic jobs](automatic-jobs.md)
