# Customer bot

What your customers see in the bot, so that you can guide them. The buttons are in Persian. The meaning is next to each one.

## The menu

| Button | What the customer gets |
|---|---|
| «💎 سرویس‌های من» (my services) | The list of their accounts, with a page for each one |
| «🎁 دریافت سرویس رایگان» (free service) | One free test, if you set **Test service ID** |
| «🛍 خرید سرویس» (buy a service) | A new service, or a renewal or reserve for one they have |
| «💰 افزایش موجودی» (add balance) | The top-up: bank account, amount, then the receipt |
| «👤 پروفایل من» (my profile) | The balance, the number of invited friends, the invite link and the history |
| «💲 تعرفه سرویس‌ها» (prices) | The plans on sale with their prices, at most 20 |
| «💭 پشتیبانی آنلاین» (support) | Links to you and to your channel |
| «❔ راهنما» (help) | The help links for each device from **Settings** |

`/start` and `/help` send the welcome message and the menu again.

## The page of a service

It shows the status, the plan, the reserve, the end date, the time and data left, the number of devices and the subscription link. The buttons are:

| Button | What it does |
|---|---|
| «🔳 دریافت کد QR» (get the QR code) | Sends the link as a picture to scan |
| «🔄 به‌روزرسانی مصرف» (refresh the usage) | Shows the newest saved numbers |
| «🛍 تمدید یا رزرو بسته» (renew or reserve) | Buys the next package. Not shown for a test account, or when there is a reserve |
| «↩️ لغو بسته رزرو» (cancel the reserve) | Cancels the reserve and returns its price to the balance |
| «🔗 تعویض لینک اشتراک» (replace the link) | Makes a new link. The old link and every device that uses it stop working |
| «✏️ تغییر نام سرویس» (rename) | Gives the service a name of 1 to 40 characters |

## Buying

1. The customer chooses a plan. The bot offers the 20 shortest enabled plans. The free test takes one of these places but is not shown.
2. The bot shows the price, the discounts, the amount to pay and the balance. The customer can enter a discount code here.
3. If the balance is enough, «✅ تأیید خرید» (confirm the purchase) buys it. The money leaves the balance at once.
4. If it is not enough, the bot offers a top-up. After you approve it, the customer gets a button to finish the same purchase.

The service is delivered within about a minute. There is no online payment. Customers pay to a bank account and send the receipt.

## The history

«📜 سوابق حساب» (account history) in the profile shows the last 10 balance changes, orders and payments. A rejected payment shows your reason.

## Rules and limits

- A customer is registered when they first press Start. A customer who opens an invite link is counted for the person who invited them only then.
- A customer with **Force Join Channel** must be a member of your channel before the bot answers.
- A banned customer gets a short note for everything except support.
- A customer has only one open top-up at a time, and one reserve for each service.
- The free test can be taken again after 3 days by default. It is delivered like any other order.
- An amount the customer starts to enter is forgotten after 15 minutes. The bot waits 24 hours for the receipt. «انصراف» (cancel) leaves the step.
- A receipt is a picture or a PDF of at most 10 MB.
- `/game` opens a web game only if `WEB_APP_URL` is set in the `/opt/elora/.env` file. It is empty by default, and then the command does not answer.

## Related pages

- [Help a customer](../how-to/help-a-customer.md)
- [Subscription link](subscription-link.md)
- [Services](services.md)
- [Verify a top-up](../how-to/verify-a-top-up.md)
