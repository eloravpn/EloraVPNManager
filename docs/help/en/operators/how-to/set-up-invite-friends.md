# Set up Invite Friends

Reward customers who bring their friends, and send each customer their own invite link.

## Before you start

- Only owners can change the rewards and texts. Every admin can send the links.
- The bot name must be set on the **Settings** page, in the **Telegram Bot** tab. Without it there is no invite link.
- Rewards are counted in points. The value of one point in toman is fixed on the server (`CLUB_SCORE_PRICE`, 1000 by default). A reward goes to the balance of the customer as a bonus.

## Steps

1. Open **Settings** and choose the **Invite Friends** tab.
2. Set the reward levels. Each level has the number of friends already rewarded, the points, and when to pay: **After first purchase** or **On joining**. The first level always starts at 0. **Add level** adds one.
3. Set **Friend bonus (points)**, the reward of the new friend. 0 means no reward.
4. Set **Order percent (%)**. The inviter gets this percent of every completed order of the friend, not only the first one. 0 turns it off.
5. Set **Monthly cap (rewarded invites per inviter)**. 0 means no limit.
6. Check **Invite message**, **Share text** and **Button label**. Keep `{invite_link}` in the invite message.
7. Press **Save**. These settings work at once, without a restart.
8. To send the links, open **Campaigns** and press **Invite friends**. Choose the audience, press **Send test to me**, and then **Send**.

An example with invented numbers: with 5 points for a level, a point value of 1000 toman and 5 percent of orders, a friend who buys for 200,000 toman brings the inviter 5,000 toman for the invite and 10,000 toman for the order.

## Check that it worked

Customers find their link in «👤 پروفایل من» in the bot. After a friend buys, the inviter gets a bonus on the **Transactions** page. Rewards are paid every hour by default.

## If something goes wrong

- **An inviter got no reward.** Check that the friend was new and opened the bot with the link the first time. A friend counts for one inviter only.
- **The friend joined, but nothing was paid.** With **After first purchase**, the reward comes after a completed order above 0. With **On joining**, the friend must be in your main channel, if one is set in **Settings**. Without a channel, opening the bot with the link is enough.
- **The inviter reached the monthly cap.** The reward is not lost. It is paid in a later month.

## Related pages

- [Settings](../reference/settings.md)
- [Campaigns](../reference/campaigns.md)
- [Transactions](../reference/transactions.md)
