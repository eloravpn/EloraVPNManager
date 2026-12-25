# Set up automatic messages

Let Elora send discount codes by itself: before a service ends, after a free test, or to customers who left.

## Before you start

- The notification jobs must be on. The **Auto Messages** page shows a warning if they are off.
- For **Test to paid**, **Test service ID** must be set in **Settings**, in the **Telegram Bot** tab.

## Steps

1. On the **Discount Codes** page, make an offer with **Personal codes**. Set **Each code works for (days)**, for example 7, so that each customer has the same time to use it.
2. Open **Auto Messages** and press **Edit** on the card you want.
3. Choose the **Offer** and set **Days** and **Daily limit**. Start with a low limit.
4. Read the **Message** and change it if you want. Keep `{discount_code}` in it.
5. Press **Send test to me** and read the message in your own Telegram, which must be [linked](link-telegram.md) to your admin login. Then press **Save**.
6. Turn on the switch of the card. A window shows what will happen. Press **Switch on**.

## Check that it worked

The card is on and shows how many customers match now. After some hours, the number of sent messages goes up. **Test to paid** and **Win back** are sent only from 10:00 to 21:00, Tehran time.

## If something goes wrong

- **The card says it is on but not sending.** The reason is next to it: the offer is paused, ended, used up or not started. Fix the offer or choose another one.
- **Customers match, but nothing is sent.** Check the rules of the offer. A customer who cannot use the code gets no message. The daily limit may also be reached.
- **The offer is not in the list.** It has a shared code. Only offers with personal codes can be chosen.

## Related pages

- [Auto Messages](../reference/auto-messages.md)
- [Discount Codes](../reference/discount-codes.md)
- [Run a discount](run-a-discount.md)
