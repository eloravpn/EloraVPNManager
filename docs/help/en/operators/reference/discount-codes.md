# Discount Codes

A discount code lowers the price when a customer pays for a service in the bot. The **Discount Codes** page is where you make offers, pause them and see their results. One offer is one set of rules; it can have one shared code or many personal codes.

## Fields and columns

### Discount

| Field | Meaning |
|---|---|
| **Name** | The name of the offer. The customer sees it when a code is saved |
| **Kind** | **Shared code**: one code for everyone. **Personal codes**: one code for each customer, made when a campaign or an automatic message sends it |
| **Code** | Only for a shared code: 4 to 32 English letters, digits, `_` or `-`. **Generate** makes one for you |
| **Type** | **Percent** (1 to 100) or **Fixed amount** in toman |
| **Largest discount (Toman)** | Only for a percent: the most a code can take off. Empty means no limit |

### When

| Field | Meaning |
|---|---|
| **Starts**, **Ends** | The time the offer is valid, in the time zone of your profile. The form shows which one. Both can be empty |
| **Each code works for (days)** | Only for personal codes: how many days a code works after it is sent. Empty means until the offer ends |

### Which services

| Field | Meaning |
|---|---|
| **All services** | On means every paid service. Off lets you choose from **Services** |
| **Add to the service's own discount** | On means both discounts count. Off means the code is refused on a service that has its own discount |

### Who can use it

| Field | Meaning |
|---|---|
| **First purchase only** | Only customers who have not bought before |
| **Purchases so far** | The least and the most number of earlier purchases |
| **Order amount** | The price after the service's own discount |
| **Total spent so far** | The sum of earlier purchases |
| **Wallet balance** | The balance of the customer |
| **Days since joining** | How long the customer has been registered |
| **Required channel** | A public Telegram channel the customer must join, besides your main channel. The bot must be an admin there |

### Limits

| Field | Meaning |
|---|---|
| **Total uses** | How many times the offer can be used by all customers. Empty means no limit |
| **Uses per customer** | Only for a shared code. A personal code works once |

### Columns of the list

| Column | Meaning |
|---|---|
| **Code** | The shared code, or "Personal" |
| **Uses** | The uses so far, and the limit if there is one |
| **Sales** | What customers paid in orders with this offer |
| **Cost** | The discount given |
| **Status** | See the next table |

| Status | Meaning |
|---|---|
| **Active** | Codes work now. Near the end you see how many days are left |
| **Scheduled** | The start time has not come |
| **Ended** | The end time has passed |
| **Used up** | The total uses are finished |
| **Paused** | You stopped it |

## Actions

**New discount** at the top of the page makes an offer. The ⋮ menu of each row has:

| Action | What happens |
|---|---|
| **Results** | Shows the numbers of the offer and every order that used it |
| **Edit** | Changes the offer, except its kind and its code |
| **Copy code link** | Copies a link that opens the bot and saves the code. Only for a shared code |
| **Pause**, **Resume** | Stops the codes, or makes them work again |
| **Duplicate** | Opens a new offer with the same rules |
| **Delete** | Deletes an offer that was never used or sent |

On the results page, **Codes sent** and **Codes used** show how many personal codes were sent and used. **Amount received** is what customers paid. Canceled orders are left out.

## Rules and limits

- The code is checked twice: when the customer saves it, and again at payment.
- A customer has one saved code at a time. A new code replaces it.
- A personal code works only for its own customer. For anyone else the bot says the code is not valid.
- A purchase here means a paid or completed order that cost more than 0 or used a code. A free test does not count.
- A free service cannot take a code.
- Canceling an order gives the use back. The code works again if the offer is still valid.
- An offer that was used or sent, or that an automatic message uses, cannot be deleted. Pause it.
- Moving the end of an offer also moves the end for codes already sent, but not the days of each code.
- After 10 different wrong codes in 10 minutes, the bot refuses all codes from that customer until some of that time has passed.

## Related pages

- [Run a discount](../how-to/run-a-discount.md)
- [Campaigns](campaigns.md)
- [Auto Messages](auto-messages.md)
