# Hosts

A host is one server that runs the 3x-ui panel. Elora signs in to that panel to add customers, turn them on and off, and read their traffic. On the **Hosts** page you connect servers and choose which of their inbounds customers use.

## Fields and columns

### The form

| Field | Meaning |
|---|---|
| **Name** | The name shown in the panel |
| **Zone** | The zone this server belongs to |
| **Panel address** | The domain or IP address of the 3x-ui panel, without `https://` and without the port. It must be unique. Never write `localhost`, even if 3x-ui runs on the same server as Elora |
| **Port** | The port of the 3x-ui panel |
| **Use HTTPS** | On means Elora uses `https`. Off means `http` |
| **Panel path** | Normally `/panel/api`. If the 3x-ui panel has a secret path, put it first, for example `/secret/panel/api` |
| **Sign in with** | **Username and password**, or an **API token** that you made in the 3x-ui panel. A saved password or token is never shown. When you edit a host, leave the field empty to keep it |
| **Inbounds** | The inbounds of the server. Ticked ones are used by Elora. Each has a **Name** and, where the type allows it, a **Flow** |
| **Address for customer links** | Where customers connect, if this is not the panel address, for example `vpn.example.com`. See the rules below |
| **IP** | Optional. The IPv4 address of the server, as a note for you. It must be unique |
| **Host is on** | Off hides the links of this host and turns its accounts off on the server |

### The list

| Column | Meaning |
|---|---|
| **Panel address**, **IP**, **HTTPS** | The same as in the form |
| **Accounts** | **On**, **Turning off**, **Off** or **Off, accounts may still work on the server**. [Inbounds and links](inbounds.md) explains each one |
| **Last contact** | When Elora last reached the server, or since when it could not, with the reason |
| **Modified** | The last change |

The **Zone** list above the table shows the hosts of one zone.

## Actions

**New host** at the top of the page adds a server. See [Add a server](../how-to/add-a-server.md). The other actions are in the ⋮ menu of each row.

- **Test** checks the server step by step and names what is wrong: the address, the port, the certificate, the sign-in, the x-ui version, Xray, the inbounds and the addresses that customers connect to. Each step says **OK**, **Warning**, **Failed** or **Skipped**. It works on a host that is off too.
- **Connect**, in the form, makes the same check before you save, without the addresses of customers. Then it lists the inbounds in x-ui.
- **Refresh** reads all inbounds of the host from 3x-ui at once. The result is on the **Inbounds** page, in **x-ui state**.
- **Switch links to x-ui** shows all links of the host that have fixed values, and lets them follow x-ui. See [Let old links follow x-ui](../how-to/let-old-links-follow-x-ui.md).
- **Edit**, **Copy**, **Delete**, **Turn off on the server** and **Stop trying** are explained below.

### Edit a host

- You can change the settings and turn the host off while the server does not answer. Only new inbounds need **Connect** first.
- Saved inbounds are ticked. When you untick one and save, Elora deletes its links and the accounts that it made on this inbound. The inbound itself stays in x-ui, and so do clients that Elora did not make. This cannot be undone.
- If the server does not answer then, nothing is saved. You can choose **Remove from Elora only**: Elora forgets the inbound, but its accounts stay on the server and may still work there.

### Copy a host

1. Choose **Copy**. A form opens with the settings and inbounds of the old host. The panel address, the password, the IP and the address for customer links are empty, and the host is off.
2. Fill in the new server and press **Connect**. Inbounds with the same ID, type and port as on the old host are ticked, with their names, flows and links. An inbound that is off on the old host is off on the new one too.
3. Press **Save**.
4. Open **Links** of each inbound on the **Inbounds** page. The new links follow x-ui. A link that would still lead to the old server starts hidden, and so does one that had fixed values or its own address. Check it, correct its values and turn **Show to customers** on.
5. Edit the new host and turn **Host is on** on.

### Turn a host off and on

- When you turn **Host is on** off, customers no longer get the links of this host. Elora also turns its accounts off on the server and counts their last traffic, so open connections stop.
- Until that is done, the host says **Turning off**. If the server does not answer, Elora tries again by itself. It waits longer after each try, up to an hour. Reload the page to see the new state.
- If the server is gone for good, choose **Stop trying**. Its accounts may still work there.
- **Off, accounts may still work on the server** means that Elora did not turn the accounts off. You see it after **Stop trying**, and on hosts that were already off when you updated to the version that added this. Choose **Turn off on the server** to do it now.
- When you turn the host on again, its accounts work again within a few minutes. Inbounds that you turned off one by one stay off.

### Delete a host

- **Delete** first deletes the accounts that Elora made on the server. Then it removes the host, its inbounds and their links from Elora. The inbounds stay in x-ui.
- If the server does not answer, nothing is removed. You can then choose **Remove from Elora only**. The accounts stay on the server and may still work there.
- A very large host can take too long to delete. Turn it off first, wait until it says **Off**, and then delete it. If that fails too, choose **Remove from Elora only**: its accounts are already off.

## Rules and limits

- Only owners can open this page.
- Do not add the same inbound of a server under two hosts. Each host would turn the accounts of the other on and off. If you delete one of the two hosts, the accounts of the other stop too, until Elora makes them again a few minutes later.
- Turn **Use HTTPS** on whenever the 3x-ui panel has a certificate. With `http` the password travels without protection.
- When you change the panel address, the port or the panel path, or turn **Use HTTPS** off, write the password or token again. This way a saved password never goes to a new place by itself. Another way to sign in also needs its own password or token.
- Moving a host that is on to another server does not turn off the accounts on the old server. Turn the host off first and wait until it says **Off**. Then change the address and turn it on again. If you change the address while the host still says **Turning off**, accounts on the old server may stay on. Elora looks for its inbounds under the same IDs on the new server.
- When you move a host to another zone, the accounts of the old zone are removed from the server and those of the new zone are created. This takes a few minutes and happens while the host is on. Turn the host off first, wait until it says **Off**, and then change the zone and turn it on again. If you move a host that is on, the last minutes of traffic are not counted.
- You cannot change the zone in the same save that turns the host off, or while the host or one of its inbounds says **Turning off**. The last traffic must first be counted in the old zone. Change the zone when that is done.
- A link takes its address from the first of these that has one: the link itself, x-ui, **Address for customer links**, **Panel address**.
- Elora does not follow the 3x-ui panel to another address, because the password would go there too. If the panel redirects, for example from `http` to `https`, the message says so. Write the final address and port, and turn **Use HTTPS** on for `https`.
- Elora needs 3x-ui 3.5.0 or newer.
- The addresses of customers are tried from the Elora server. Customers may see something else.

## Related pages

- [Add a server](../how-to/add-a-server.md)
- [Inbounds and links](inbounds.md)
- [Zones](zones.md)
