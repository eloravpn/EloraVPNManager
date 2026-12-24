# Create, renew and complete an order

Sell a plan to a customer from the panel: a new service, a renewal or a reserve. Customers can also do this themselves in the bot.

## Before you start

- The customer must exist on the **Users** page and must not be banned.
- The plan must exist on the **Services** page, with a zone that has free room.
- Know how the customer pays: from the balance, or with money you have just received.

## Create a new service

1. Open **Orders** and press **New order**.
2. Choose the customer in **Select User**. The form shows the balance and earlier orders.
3. Press **Select Service** and choose the plan.
4. Leave **Account to renew (empty for a new one)** empty.
5. If you want, enter a **Fixed discount** or a **Discount percent**. The form shows the price to pay.
6. Leave **Order status** on **Paid**.
7. If you have just received the money, tick **Record a payment of this price now** and choose the bank account, date and method. If you do not tick it, the price is taken from the balance.
8. Press **Create order**.

If the balance is too low, the form says how much is missing. **Add to discount** lowers the price to what the balance covers. **Allow this debt** lets the balance go below zero.

## Renew a service or add a reserve

Follow the same steps, but choose the account in **Account to renew (empty for a new one)**.

| The account now | What happens |
|---|---|
| Off, because its time or traffic ended | It is renewed within about a minute. The used traffic starts from zero and the days count from today |
| Still on | The order stays **Paid** as a reserve. It starts by itself when the account turns off |

Each account can have one reserve.

## Take money for an unpaid order

1. Open **Orders** and find the order in the **Open** or **Pending** tab.
2. Choose **Take payment** in the ⋮ menu.
3. In **Received from the customer now**, enter what arrived. Enter 0 to pay from the balance only.
4. Choose the bank account, method and date.
5. Check the balance after the change, then press **Mark as paid**.

## Complete an order by hand

Paid orders are delivered automatically, so you rarely need this. Use it only when you already gave the service yourself.

1. Choose **Complete by hand** in the ⋮ menu of the paid order.
2. Choose the account you gave in **Account given to the customer**.
3. Press **Mark as completed**.

This only changes the status. It does not create or renew an account. If you use it on a reserve, the reserve is used up and the customer gets nothing for it.

## Check that it worked

- The status of the order becomes **Completed**, normally within a minute or two.
- The order has an account in the **Account** column.
- The customer gets the message «✅ سفارش … با شناسه … انجام شد.» (order done). If the link address is set in the settings, the message also has the subscription link and the end date.

## If something goes wrong

- **The order stays Paid.** If the account is still on, this is normal: it is a reserve. If not, the customer may be banned, or all zones of the plan may be full. When the zones are full, the bot tells you once. Free some room, add a server or raise the limit of the zone.
- **«This account already has a reserved order».** Cancel the first reserve, or wait until it starts.
- **«Not enough balance to place PAID order».** Record the payment, or allow the debt.
- **«There are … open orders right now» or «There are … pending orders right now».** The customer already has an unpaid order. Take payment for it or cancel it.

## Related pages

- [Orders](../reference/orders.md)
- [Correct or refund](correct-or-refund.md)
- [Customers, orders and money](../concepts/customers-orders-and-money.md)
- [Life of an account](../concepts/life-of-an-account.md)
