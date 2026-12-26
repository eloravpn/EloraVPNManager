# Zones

A zone is a group of servers. Each account belongs to one zone and works on all servers of that zone. The **Zones** page is where you create zones and set how many accounts each one can hold.

## Fields and columns

| Field | Meaning |
|---|---|
| **Name** | The name shown in the panel |
| **Max Account** | How many active accounts the zone can hold. 0 means no new account can be delivered to it |
| **Description** | A note for you |
| **Enable** | A mark for you. The **Status** filter uses it |

## Actions

**New zone** at the top of the page creates a zone. In the ⋮ menu of each row, **Edit** changes it and **Delete** removes it.

## Rules and limits

- Only owners can open this page.
- A new account from an order goes to a zone of the plan that has fewer active accounts than **Max Account**. If all zones of the plan are full, the paid order waits until there is room.
- A renewal stays in the same zone, even when that zone is full.
- An account you make by hand on the **Accounts** page is not checked against **Max Account**.
- Turning **Enable** off does not stop sales or connections in the zone. To stop new accounts, set **Max Account** to 0, or remove the zone from the plans on the **Services** page.
- A zone that has accounts or orders cannot be deleted.
- A zone that still has hosts cannot be deleted. First move its hosts to another zone or delete them on the **Hosts** page.
- When you move a host to another zone, the accounts of the old zone are removed from that server and those of the new zone are created there within a few minutes. This is not possible while the host or one of its inbounds says **Turning off**, or in the same save that turns the host off.
- In the sort list use **Created** or **Modified**. The other choices show an error on this page.

## Related pages

- [Servers and links](../concepts/servers-and-configs.md)
- [Hosts](hosts.md)
- [Services](services.md)
