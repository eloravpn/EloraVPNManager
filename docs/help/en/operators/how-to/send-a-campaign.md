# Send a campaign

Send one message to a chosen group of customers.

## Before you start

- A delivered message cannot be taken back. Always send a test first.
- If the message gives a discount, make the offer first on the **Discount Codes** page.

## Steps

1. Open **Campaigns** and press **New campaign**.
2. Enter a **Campaign name** and choose the **Audience**. If a **Days** box appears, enter the days. The number of customers appears next to it.
3. To give a code, choose a **Discount offer**.
4. Write the **Message**. Use `{first_name}` for the name of the customer. With an offer, put `{discount_code}` where the code should be.
5. If needed, add a photo and buttons. The preview shows the result.
6. Press **Send test to me** and read the message in your own Telegram, which must be [linked](link-telegram.md) to your admin login.
7. Press **Send**. Check the number of customers in the window and confirm.

## Check that it worked

On the **Campaigns** page the status is **Sending** and **Progress** goes up. With the default settings, 600 messages take about 10 minutes. At the end the status is **Completed**.

## If something goes wrong

- **You see a mistake while it is sending.** Choose **Cancel campaign** in the ⋮ menu. Messages that are not sent yet are stopped. The others stay with the customers.
- **Some messages failed.** Click the failed number. Most often those customers have blocked the bot.
- **Progress does not move.** Another campaign may be ahead of it, or the sending job is off on the server.
- **The campaign is refused as already sending.** The same campaign was sent a few minutes ago. Check the list before you send again.

## Related pages

- [Campaigns](../reference/campaigns.md)
- [Run a discount](run-a-discount.md)
- [Notifications](../reference/notifications.md)
