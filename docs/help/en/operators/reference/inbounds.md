# Inbounds

An inbound is one entry on a server, made in its 3x-ui panel. The **Inbounds** page tells Elora which entries exist, so that it can add customers to them. Elora does not create the inbound on the server: make it in 3x-ui first.

## Fields

Elora works with these fields:

| Field | Meaning |
|---|---|
| **Remark** | The name shown in the panel |
| **Key** | The ID of the inbound in the 3x-ui panel. It must be exactly right |
| **Host** | The server the inbound is on |
| **Type** | The protocol: VLESS, VMESS, Trojan or Shadowsocks. It must match 3x-ui |
| **Flow** | The flow of VLESS customers. Choose **None** if 3x-ui does not use one |
| **Enable** | Off means Elora does not manage this inbound and its configs disappear from the subscription |

The other fields are notes about the inbound. What the customer's app receives comes from the **Inbound Configs** page. These notes are **Port**, **Domain**, **Request Host**, **SNI**, **Address**, **Path**, **Security** and **Develop**. The form still asks for **Port**, **Domain** and **Security**.

## Actions

**New inbound** at the top of the page adds an inbound. The **Host** list above the table shows the inbounds of one server. The other actions are in the ⋮ menu of each row.

- **Edit** changes the fields.
- **Delete Clients** removes all Elora customers from this inbound on the server. If the inbound is on, active customers are added again within about a minute.
- **Delete** removes the inbound and its configs from Elora. Customers stay on the server.

## Rules and limits

- Only owners can open this page.
- One host cannot have two inbounds with the same **Key**.
- **Test** on the **Hosts** page says when an inbound that is on here is missing or off in 3x-ui.
- After you add an inbound, all active accounts of its zone are added to it within about a minute.
- Elora names its customers on the server with the key, an underscore and the client ID, for example `3_ali`. A client you made by hand in 3x-ui with a name like this is removed. Clients with other names are left alone.
- A change of **Domain** on an existing inbound is not saved. This does not affect customers.
- **Delete Clients** closes its window even when the server refuses. Check the result in 3x-ui.

## Related pages

- [Add a server](../how-to/add-a-server.md)
- [Hosts](hosts.md)
- [Inbound Configs](inbound-configs.md)
