# Accounts

An account is one VPN service of one customer. It has a link, a time limit, a traffic limit and a zone. The **Accounts** page shows all of them.

## Columns and filters

| Column | Meaning |
|---|---|
| **Customer** | Who owns the account |
| **Service** | The plan, or the title you gave it |
| **Usage** | Used traffic and the traffic limit |
| **Time left** | Days until the end. Hold the pointer on it to see the start and end dates |
| **Status** | On or off |
| **Modified** | When it last changed |

Above the list are the numbers of active, disabled and all accounts. Test accounts are not counted there, but they are in the list. The search box finds an account by its title, client ID, UUID or customer. The **Filters** icon filters by customer and status.

## Actions

**New account** makes an account by hand. The other actions are in the ⋮ menu of each row.

- **Edit** changes the fields below.
- **Usage** shows download and upload by hour or by day.
- **Copy Link** copies the subscription link.
- **Reset** sets the used traffic to 0. It does not turn an account on that is off.
- **Delete** removes the account for good. The customer's link stops working and no money is returned.

## Fields

| Field | Meaning |
|---|---|
| **Active** | On or off |
| **Customer** | The owner. It cannot be changed later |
| **Data limit** | The traffic limit in GB. 0 means unlimited |
| **Expiry date** | When it ends. On a running account the buttons add days to the current end date |
| **IP Limit** | How many IP addresses can use the account at the same time. 0 means unlimited |
| **Host Zone** | The group of servers that serves this account |
| **User Title**, **Service Title** | Names that help you and the customer recognize it |
| **UUID**, **Client ID (email)** | The identity of the account on the servers. The UUID is the last part of the subscription link |

## Rules and limits

- An account made here has no order and costs the customer nothing. To sell, create an order.
- The system turns an account off when its time or traffic ends. More days or more traffic does not turn it on again: turn **Active** on in the same form, or sell a renewal.
- Changes reach the servers within a minute or two.
- When you turn a host or an inbound off, its accounts are turned off there only. They stay **Active** here and work on the other hosts and inbounds of the zone. See [Hosts](hosts.md).
- A new **IP Limit** on an existing account is saved in the panel, but it does not reach the servers until the link is replaced or the zone changes.
- When you change the zone, the link stays the same, but the customer must update the subscription in their app.
- Changing the UUID stops the current link. Send the customer the new one.
- An account with a paid reserve cannot be deleted. Cancel the reserve order first.
- Adding days or traffic to all active accounts at once has no button in the panel. Developers can do it with the API: `PUT /api/accounts/bulk_extend`.

## Related pages

- [Help a customer](../how-to/help-a-customer.md)
- [Life of an account](../concepts/life-of-an-account.md)
- [Subscription link](subscription-link.md)
