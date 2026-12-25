# Use the payment bot

Set up the payment bot, keep up with new requests, and change a bonus without opening the panel.

## Before you start

- Make a second bot with `@BotFather`. It must not be the customer bot.
- [Link your Telegram](link-telegram.md) to your admin login. Every admin who did this can use the payment bot.

## Steps

1. The first time, an owner opens **Settings** in the panel, chooses the **Telegram Bot** tab, fills **Telgeram Payment API Token**, presses **Save** and then **Restart server**.
2. Open the payment bot in Telegram and press Start. The menu «پنل مدیریت شارژ» (top-up management) appears.
3. Wait for requests. Each new top-up arrives by itself, first the receipt and then a card with buttons. The page on verifying a top-up explains the decision.
4. To see what is still open, press «درخواست‌های در انتظار» (waiting requests, with their number) or send `/pending`.
5. To change a bonus, press «حساب‌های پرداخت» (payment accounts) and choose the bank account. Every admin sees its bonus rule there. Only owners also see these buttons:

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

- **The bot says «شما دسترسی مدیریت ندارید.» (you have no admin access).** This Telegram account is not linked to an admin, or the admin is disabled. Look at the **Telegram** tab of your profile.
- **The bot says «فقط مالک می‌تواند حساب‌های پرداخت را تغییر دهد.» (only an owner can change payment accounts).** Ask an owner to make the change.
- **No card arrives.** Press Start in the payment bot, and check that **Payment receipts** is on in the **Preferences** tab of your profile. The request is in **Payments** in any case. When a card reached no admin at all, the customer bot warns the admins who get **System problems**.
- **The card comes without a receipt.** The picture could not be fetched. Ask the customer for it before you approve.
- **The bonus did not change for an old request.** The bonus is calculated when you approve, with the rule of that moment. An approved request does not change.

## Related pages

- [Verify a top-up](verify-a-top-up.md)
- [Admin commands and notices](../reference/admin-and-payment-bots.md)
- [Settings](../reference/settings.md)
