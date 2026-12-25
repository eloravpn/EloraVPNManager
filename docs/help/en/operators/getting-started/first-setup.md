# First setup

From a fresh install to your first sale. Do the steps in this order, because each one needs the one before it.

## Steps

1. Make two bots with `@BotFather` in Telegram: one for customers and one for you to check payments. Keep both tokens secret.
2. In the panel open **Settings** and choose the **Telegram Bot** tab. Enter the two tokens, your user name, which customers see as support, and the user name of the customer bot. If you have a channel, make the customer bot an admin of it and enter the channel too. Press **Save**, and then reload the page in the browser. Without the reload, the tab can show the old values again later, and saving them puts them back.
3. Choose the **Basic** tab and look at **Subscription Base URL**. The installation has already filled it with your domain. It must be an address customers can reach, and must end with `/api/sub`. Press **Save** only if you changed it.
4. Press **Restart server** and wait a minute.
5. Link your own Telegram, or nobody gets the receipts. Open your profile with your name at the bottom of the menu, choose the **Telegram** tab and press **Link Telegram**. Then open the payment bot too and press Start.
6. Send `/start` to the customer bot once more. This makes your own customer record, which you need in step 9.
7. Create a zone, add your first server to it, and add its inbounds and inbound configs. The page on adding a server shows each step.
8. Open **Services** and create a plan with its price, days, data and zones. Customers see only enabled plans.
9. In **Settings**, choose the **Commerce** tab and press **New payment account**. Enter the bank card that customers pay into. The **User** field is needed: choose your own user from step 6.
10. If you want a free test, create one more plan with a price of 0. Put its ID in **Test service ID** in the **Telegram Bot** tab, save, and restart.
11. Try it as a customer: open the customer bot, top up a small amount, approve it in the payment bot, and buy a plan.

## Check that it worked

After the purchase, the order is **Completed** within about a minute, the customer bot sends the connection link, and an app connects with it.

## If something goes wrong

- **A bot does not answer.** The token is wrong, or the server was not restarted after saving.
- **The payment bot sends you nothing.** Press Start in that bot. Check in your profile that your Telegram is linked and that **Payment receipts** is on.
- **The bot says there is no service for sale.** No enabled plan exists, or the only plan is the free test.
- **The order stays Paid.** The zones of the plan are full or not set. See the **Max Account** of the zone.
- **The link does not open.** The subscription address is wrong, or its port is closed.

## Related pages

- [Tour of the panel](tour-of-the-panel.md)
- [Add a server](../how-to/add-a-server.md)
- [Link your Telegram](../how-to/link-telegram.md)
- [Manage admins](../how-to/manage-admins.md)
- [Services](../reference/services.md)
- [Settings](../reference/settings.md)
- [Verify a top-up](../how-to/verify-a-top-up.md)
