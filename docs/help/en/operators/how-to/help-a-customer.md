# Help a customer

Solve the most common requests: find the problem, give more time, replace a link, cancel a reserve, or ban a customer.

## Before you start

Ask the customer for their Telegram username or the ID of their service. Find them with the search box on the **Users** page, then choose **Manage Accounts** in the ⋮ menu.

## The service does not connect

1. Look at **Status** on the **Accounts** page. If the account is off, look at **Usage** and **Time left**. One of them has ended, or the customer is banned.
2. If the account is on, ask the customer to update the subscription in their app.
3. If it still does not connect, choose **Copy Link** and send the link again.
4. If many customers of one zone have the same problem, the server is the cause. Check it on the **Hosts** page.

## Give more time or traffic

1. Choose **Edit** in the ⋮ menu of the account.
2. Press a button under **Expiry date** to add days, or raise **Data limit**.
3. If the account is off, turn **Active** on.
4. Press **Save changes**.

This is a gift: no order is made and no money is taken.

## Replace a link that was shared

The customer can do this in the bot. They open the service in «💎 سرویس‌های من» (my services), press «🔗 تعویض لینک اشتراک» (replace the link) and confirm. The button is shown only while the service is on.

The old link stops within a few minutes. The used traffic and the time do not change. The customer must enter the new link on all their devices.

## Cancel a reserve

The customer can press «↩️ لغو بسته رزرو» (cancel the reserve) on the service in the bot. To do it yourself, open **Orders**, find the **Paid** order of that account and choose **Cancel order**. The price goes back to the balance.

## Ban a customer or lift the ban

1. Choose **Edit** in the ⋮ menu of the customer on the **Users** page.
2. Turn **Banned** on and press **Save**.

Within about a minute all their services turn off and the bot tells them. Until you lift the ban they can only use the support button. They cannot buy, renew or top up. Their balance, paid orders and reserves are kept, but the days of their services keep passing.

To lift the ban, turn **Banned** off. The services that the ban turned off are turned on again, if they still have time and traffic.

## Check that it worked

- **Status** of the account on the **Accounts** page shows the new state.
- The customer can connect after updating the subscription.

## If something goes wrong

- **The account turns off again by itself.** The time or traffic has still ended, or the customer is banned.
- **The customer does not get messages from the bot.** They may have blocked the bot, or **Telegram Chat ID** is wrong.
- **The bot asks the customer to join a channel.** Turn **Force Join Channel** off for this customer if they cannot join.

## Related pages

- [Users](../reference/users.md)
- [Accounts](../reference/accounts.md)
- [Correct or refund](correct-or-refund.md)
- [Life of an account](../concepts/life-of-an-account.md)
