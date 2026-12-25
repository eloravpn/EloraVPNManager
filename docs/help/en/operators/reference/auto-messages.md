# Auto Messages

An automatic message sends a personal discount code to a customer at the right moment, without any work from you. The **Auto Messages** page has three of them. All three are off until you turn them on.

## The three messages

| Message | Who receives it and when |
|---|---|
| **Renew early** | A customer whose service ends soon and who has not renewed. You choose 3 to 14 days before the end |
| **Test to paid** | A customer whose free test ended and who has never bought. You choose 0 to 14 days after the end |
| **Win back** | A customer who bought before and has no active service. You choose 7 to 365 days after the last service ended |

## Fields

| Field | Meaning |
|---|---|
| **Offer** | The discount offer. Only an offer with personal codes can be chosen |
| **Days** | The time before or after the end of the service |
| **Repeat after days** | Only for **Win back**: 30 to 365 days between two messages |
| **Daily limit** | The most messages in 24 hours, 1 to 1000 |
| **Message** | The text. It must contain `{discount_code}` |

`{first_name}` works in all three. `{service_name}` and `{days_left}` work only in **Renew early**.

Each card also shows how many customers match now, and for the last 30 days and all time: messages sent, codes used, sales and cost.

## Actions

The switch on each card turns the message on or off. **Edit** opens the settings, where **Send test to me** sends the message to your own linked Telegram and **Save** keeps your changes.

## Rules and limits

- To turn a message on, its offer must be active or scheduled.
- If the offer is later paused, ended or used up, the message stays on but sends nothing. The card tells you why.
- The rules of the offer count too. A customer who cannot use the code gets no message.
- **Renew early** is sent at most once in 7 days for each service. That customer does not also get the ordinary three-day reminder for the same end date.
- **Test to paid** is sent once to each customer, and only for tests that ended in the last 30 days. It needs a free test service in the settings.
- **Win back** is sent at most 3 times after the last purchase.
- **Test to paid** and **Win back** are sent every hour from 10:00 to 21:00, Tehran time. **Renew early** goes with the expiry reminders, by default every 3 hours, day and night.
- If the notification jobs are off on the server, nothing is sent. The page shows a warning.

## Related pages

- [Set up automatic messages](../how-to/set-up-automatic-messages.md)
- [Discount Codes](discount-codes.md)
- [Automatic jobs](automatic-jobs.md)
