# Life of an account

An account goes through the same stages from the purchase to the end. Most steps happen by themselves.

## The stages

| Stage | What happens |
|---|---|
| Created | A paid order makes the account. The panel chooses a zone with room and the customer gets the link |
| On | The customer connects. The panel reads the used traffic from the servers every few minutes |
| Near the end | The bot reminds the customer when 80 and 95 percent of the traffic is used, and in the last 3 days and the last day |
| Off | The time or the traffic has ended. The account is turned off on the servers |
| Renewed | A paid order for the same account turns it on again, with the same link |
| Removed | Only if automatic removal is switched on: an account that stays off is deleted after a warning |

## What a renewal does

The used traffic starts from zero, the days count from that day, and the account gets the limits of the new order. The link does not change. If the old zone is still part of the plan, the account stays there.

## What a reserve does

A customer can renew before the end. Because the account is still on, the order waits as a reserve. When the account turns off, the reserve starts within a minute or two. Unused days and traffic of the old period are not carried over.

A customer with a reserve gets no reminders, because there is nothing to buy.

## What a ban does

A ban turns the services off and marks them. When the ban is lifted, only the marked services are turned on again. A reserve does not start during a ban, and a banned customer's accounts are not removed automatically.

## Test accounts

The free test plan makes a test account. It gets no reminders about traffic or the end date, and is not counted on the **Accounts** page. If automatic removal is switched on, it is deleted without a warning after it ends, or when it was never used.

## An example with invented numbers

1. Ali buys 30 days and 50 GB. The account is on within about a minute.
2. On day 20 the use reaches 80 percent and the bot reminds Ali. Ali buys a reserve.
3. On day 25 the 50 GB are used. The account turns off, the reserve starts, and Ali has 30 new days and 50 GB with the same link.

Ali lost the 5 days that were left, because the traffic ended first.

## Related pages

- [Accounts](../reference/accounts.md)
- [Create, renew and complete an order](../how-to/create-renew-and-complete-an-order.md)
- [Automatic jobs](../reference/automatic-jobs.md)
