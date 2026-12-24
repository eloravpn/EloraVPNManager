# Use the payment bot

Set up the payment bot, keep up with new requests, and change a bonus without opening the panel.

## Before you start

- Make a second bot with `@BotFather`. It must not be the customer bot.
- Know your numeric Telegram ID. Only this person can use the payment bot.

## Steps

1. In the panel open **Settings**, choose the **Telegram Bot** tab, and fill **Telgeram Payment API Token** and **Telgeram Admin ID**. Press **Save**, then **Restart server**.
2. Open the payment bot in Telegram and press Start. The menu «پنل مدیریت شارژ» (top-up management) appears.
3. Wait for requests. Each new top-up arrives by itself, first the receipt and then a card with buttons. The page on verifying a top-up explains the decision.
4. To see what is still open, press «درخواست‌های در انتظار» (waiting requests, with their number) or send `/pending`.
5. To change a bonus, press «حساب‌های پرداخت» (payment accounts) and choose the bank account. Then:

| Button | What it does |
|---|---|
| «تغییر وضعیت» (change status) | Turns the account on or off at once. Customers do not see an account that is off |
| «ویرایش آستانه» (edit the threshold) | Asks for the amount above which the bonus starts. Send `-` to remove it |
| «ویرایش درصد» (edit the percent) | Asks for a whole number from 0 to 100 |
| «حذف بونس» (remove the bonus) | Removes the threshold and the percent at once, without a question |

6. To leave a step without finishing it, send `/cancel`.

## Check that it worked

After a change the bot says «تغییرات ذخیره شد.» (changes saved), and the same values are in the **Commerce** tab of **Settings**.

## If something goes wrong

- **The bot says «شما دسترسی مدیریت ندارید.» (you have no admin access).** The numeric ID in **Settings** is not yours, or the server was not restarted.
- **No card arrives.** Press Start in the payment bot. The customer bot warns you when a card could not be delivered. That request is still in **Payments**.
- **The card comes without a receipt.** The picture could not be fetched. Ask the customer for it before you approve.
- **The bonus did not change for an old request.** The bonus is calculated when you approve, with the rule of that moment. An approved request does not change.

## Related pages

- [Verify a top-up](verify-a-top-up.md)
- [Admin commands and notices](../reference/admin-and-payment-bots.md)
- [Settings](../reference/settings.md)
