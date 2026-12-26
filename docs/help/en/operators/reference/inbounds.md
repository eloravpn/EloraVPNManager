# Inbounds and links

An inbound in Elora stands for one inbound on an x-ui server. Its links are what customers get in their subscription. Both are on the **Inbounds** page of the panel, which only owners can open.

## Fields and columns

### The list of inbounds

| Column | Meaning |
|---|---|
| **Name** | The name in Elora. Customers see it only when a link has no name of its own. |
| **Host** | The x-ui server it is on. |
| **Type** | Protocol, network and security. After the first read they come from x-ui. |
| **Port** | The port in x-ui. It is empty until x-ui was read. |
| **Accounts** | Whether the accounts of this inbound are on. See the next table. |
| **x-ui state** | What x-ui said last. See the table below that. |
| **Links** | The number of links, or for example "1 of 3 shown" when customers do not get all of them. |

The search looks in the names of the inbound and its host, and in the name, search label, address, request host and SNI of its links, also when they come from x-ui.

### Accounts

| State | Meaning |
|---|---|
| **On** | Elora manages the accounts on this inbound, and they work. |
| **Turning off** | It is off here, but the accounts are not off on the server yet. Elora tries again by itself until it is done. |
| **Off** | The accounts are off on the server, and their last traffic is counted. |
| **Off: host is off** | The same, because the whole host is off. The inbound comes back when you turn the host on. |
| **Off, accounts may still work on the server** | Elora did not turn the accounts off on the server. You see it when the inbound was already off when you updated to the version that added this, or after **Stop trying**. Choose **Turn off on the server**. |

### x-ui state

| State | Meaning | What to do |
|---|---|---|
| **OK** | x-ui has the inbound, and it is on. | Nothing. |
| **Not read yet** | Elora has not read it from x-ui yet. | Wait, or refresh the host. |
| **Off in x-ui** | The inbound is switched off in x-ui. Customers do not get its links, except those with fixed values. | Switch it on in x-ui if customers should use it. |
| **Not reached** | The server did not answer, or refused the sign-in. | Check the server and its sign-in details on the **Hosts** page. |
| **Missing in x-ui** | x-ui has no inbound with this ID. | If it has another ID now, edit the ID here. If it is gone, delete the inbound here. |
| **Other type in x-ui** | x-ui has another protocol under this ID. | If the inbound has another ID now, edit the ID here. |
| **Host is off** | The host is off. | Turn the host on if customers should use it. |

### An inbound

| Field | Meaning |
|---|---|
| **Name** | Required, up to 128 characters. |
| **x-ui id** | The ID of the inbound in x-ui. You see it only while x-ui was not read yet, or while the inbound is missing or has another type there. |
| **Flow** | The flow for the accounts and links of this inbound. |
| **Accounts on** | Off hides the links and turns the accounts off on the server. |

### A link

A link takes its values from x-ui. When you change the port or the security in x-ui, the link changes too. A field that you fill in here always wins. An empty field shows what x-ui has now, for example "From x-ui: 443".

| Field | Meaning |
|---|---|
| **Name** | The text that names the link for the customer. Empty: the name of the inbound. |
| **Inbound** | The inbound it belongs to. You can move a link to another one. |
| **Address**, **Port** | Where the customer's app connects. Fill them in when customers connect through another address, for example a CDN. |
| **Security**, **SNI**, **Finger Print**, **ALPN** | Security of the connection. The form shows only those that the inbound uses. |
| **Request Host**, **Path** | Shown only when the network of the inbound uses them. |
| **Network**, **Public key**, **Short ID**, **SpiderX** | Shown only when the link already has its own value. |
| **Search label** | Never in the link itself. The search uses it. |
| **Show to customers** | Off: no customer gets the link. |
| **Develop (test only)** | On: customers do not get the link in their normal subscription. |

### A link with fixed values

Links from older versions of Elora have the mark **Fixed values**. They stay exactly as they are and do not follow x-ui. Their form has all fields, and you must change them by hand when the inbound changes in x-ui. Any **Type** in them is sent to customers as VLESS.

**Switch to x-ui** turns such a link into one that follows x-ui. See [Let old links follow x-ui](../how-to/let-old-links-follow-x-ui.md).

## Actions

- **Add inbounds** opens the **Hosts** page. Edit the host there, press **Connect**, tick the inbounds and save. It creates nothing in x-ui. A new inbound gets one link that takes everything from x-ui.
- **Links** opens the links of an inbound. There you can add, edit, duplicate and delete them, and copy a sample. A sample does not work for connecting: each customer gets their own ID in the link.
- **Duplicate** makes a copy of a link, with " Clone" after its name and **Develop (test only)** on. Edit it and switch that off when it is ready.
- **Switch to x-ui** is on links with fixed values. It shows the old and the new link before anything changes.
- **Edit** changes the name, the flow and **Accounts on**.
- **Turn off on the server** is there only when the state is **Off, accounts may still work on the server**. It turns the accounts off there now.
- **Delete clients** deletes the accounts that Elora made on this inbound from x-ui. While **Accounts on** is on, Elora adds active accounts again. It does not work while the inbound is missing or has another type in x-ui.
- **Delete** first deletes the accounts that Elora made on this inbound from the server. Then it removes the inbound and all its links from Elora. The inbound itself stays in x-ui. If the server does not answer, nothing is removed, and you can choose **Remove from Elora only**. The accounts then stay on the server and may still work there.
- **Refresh**, in the row's actions on the **Hosts** page, reads all inbounds of that host from x-ui at once.

## Rules and limits

- One host cannot have two inbounds with the same **x-ui id**. An inbound cannot move to another host: add it on that host.
- After you add an inbound, all active accounts of its zone are added to it within about a minute.
- Elora names its customers on the server with the **x-ui id**, an underscore and the client ID, for example `3_ali`. A client you made by hand in x-ui with a name like this is removed. Clients with other names are left alone.
- Elora reads x-ui by itself, whenever it adds new accounts. Use **Refresh** when you do not want to wait.
- Customers get a link only when the link, its inbound and its host are all on, and the link is not for testing only.
- To test a link with **Develop (test only)** on, add `?develop=true` to the end of a subscription link and open that link in your app.
- Customers see a change after their app updates the subscription.
- **Test** on the **Hosts** page says when an inbound that is on here is missing or off in x-ui.
- While an inbound is **Missing in x-ui** or has **Other type in x-ui**, Elora adds, changes and deletes no accounts on it by itself. Customers keep its links. When x-ui has the right inbound again, Elora goes on.
- When you turn **Accounts on** off, customers no longer get the links. Elora also turns the accounts off on the server, so open connections stop. When you turn it on again, the accounts work again within a few minutes.
- If a server is gone and an inbound stays **Turning off**, choose **Stop trying** in the ⋮ menu of its host on the **Hosts** page.
- When you change the **Flow**, here or in the form of the host, Elora also changes it for the accounts that are already on the server. This takes a few minutes and needs 3x-ui 3.5.0 or newer. Connections may drop. Ask customers to update the subscription if they cannot connect.
- A very large inbound can take too long to delete. Turn it off first, wait until it says **Off**, and then delete it. If that fails too, choose **Remove from Elora only**: its accounts are already off.
- Elora writes links for VLESS, VMess, Trojan and Shadowsocks, but not for Shadowsocks 2022. For another type the link shows the reason, and customers do not get it.
- When a link has a problem, only that link is left out. Customers keep the others. The reason is in the list of links.
- When an inbound listens only on its own server, for example behind a web server, x-ui does not say where customers connect. Its first link starts hidden. Fill in **Address** and **Port**, and then turn **Show to customers** on.
- When x-ui does not answer, links keep the last values that Elora read.
- The old **Inbound Configs** page is gone. Its entries are the links here, and its address opens this page. Old entries without an inbound are not shown.

## Related pages

- [Add a server](../how-to/add-a-server.md)
- [Hosts](hosts.md)
- [Subscription link](subscription-link.md)
