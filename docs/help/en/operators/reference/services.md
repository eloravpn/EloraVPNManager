# Services

A service is a plan that customers can buy: a number of days, a data size and a price. The **Services** page is where you create and change plans.

## Fields

| Field | Meaning |
|---|---|
| **Name** | The name customers see |
| **Duration** | Days the plan lasts, counted from delivery |
| **Price** | The price in Toman, before the discount |
| **Discount** | An amount in Toman that is always taken off the price |
| **IP Limit** | How many IP addresses can use the account at the same time. This number is sent to the server; 0 means no limit |
| Data size (slider) | The traffic in GB. 0 means unlimited |
| **Host Zone** | The zones where accounts of this plan can be created |
| **Enable** | Whether the plan is active |

## Actions

**New service** at the top of the page creates a plan. In the ⋮ menu at the end of each row, **Edit** changes a plan and **Delete** removes one that has never been ordered.

The **Filters** icon shows only enabled or only disabled plans.

## Rules and limits

- A plan needs at least one zone with free room. Without it, paid orders of the plan wait and are not delivered.
- When a plan has several zones, a renewal stays in the zone of the account if the plan still has that zone, even when the zone is full. Otherwise the account moves to a random zone of the plan with free room. A new account also goes to a random zone with free room.
- A plan with orders cannot be deleted. Turn off **Enable** instead.
- A new price or duration applies to new orders. Orders that already exist keep theirs. There is one exception: a new account gets the data size the plan has when the order is delivered.
- If the discount is larger than the price, the plan is free.
- The bot offers at most 20 enabled plans, the shortest ones first. The free test counts as one of the 20.

## Related pages

- [Orders](orders.md)
- [Zones](zones.md)
- [Discount Codes](discount-codes.md)
