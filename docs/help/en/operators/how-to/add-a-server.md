# Add a server

Connect a new server, so that customers of a zone can use it.

## Before you start

- Only owners can add a server.
- Install the 3x-ui panel, version 3.5.0 or newer, on the server and create an inbound in it.
- Use a new inbound. If the inbound already has clients with names like `3_ali`, for example from another Elora, this Elora deletes every one it does not know, about a minute after you turn the host on. Never connect one inbound to two Elora panels.
- Know the address and port of that 3x-ui panel, and its username and password or an API token.
- Decide which zone the server belongs to.

## Steps

1. If you need a new zone, open **Zones**, press **New zone** and set **Max Account** higher than 0.
2. Open **Hosts** and press **New host**. Write a **Name**, choose the **Zone**, and write the **Panel address** and the **Port**. The address is a domain or an IP address, for example `panel.example.com`.
3. Leave **Use HTTPS** on if the 3x-ui panel has a certificate. If the panel has a secret path, put it first in **Panel path**, for example `/secret/panel/api`.
4. In **Sign in with**, choose **Username and password** or **API token**, and fill it in.
5. Press **Connect**. Continue only when no step says **Failed**. If a step says **Warning**, read its reason.
6. Tick the inbounds that customers should use, and check the **Name** of each. Customers see this name in their app until you give the link its own name.
7. If customers connect through another address, for example a CDN, write it in **Address for customer links**. Otherwise leave it empty.
8. To test the server before customers see it, turn **Host is on** off now, and read the next section after you save.
9. Press **Save**. If the host is on, all active accounts of the zone are added to the server within about a minute.
10. For a new zone only: open **Services** and add the zone to the plans that should use it.

## Test it before customers see it

1. Save the host with **Host is on** off.
2. Open **Inbounds** and choose **Links** in the ⋮ menu of the new inbound. Press **Edit** on its link, turn **Develop (test only)** on and save.
3. Go back to **Hosts**, edit the host, turn **Host is on** on and save. Wait about a minute.
4. Add `?develop=true` to the end of a subscription link of an account in this zone, and open it in your app.
5. When it works, edit the link and turn **Develop (test only)** off.

## Check that it worked

- The 3x-ui panel shows customers in the inbound, with names like `3_ali`.
- After updating the subscription, a customer of the zone sees the new line in the app and can connect.

## If something goes wrong

- **Address, Port or HTTPS certificate failed.** Check the panel address, the port and **Use HTTPS**, and that a firewall does not block the port.
- **Sign-in failed.** Do what the message says: it names the username or password, the API token, or the panel path.
- **x-ui version failed.** Update the 3x-ui panel to 3.5.0 or newer.
- **An inbound cannot be ticked and says "Coming later".** Elora cannot use this type yet.
- **"Connect again before you save new inbounds".** You changed the connection after **Connect**. Press it again.
- **No customers appear in 3x-ui.** Look at **Accounts** and **x-ui state** on the **Inbounds** page. **Accounts** must say **On**, and the zone must have active accounts.
- **Customers do not see the new line.** Open **Links** of the inbound: it says why a link is not shown. Check that **Develop (test only)** is off, and ask customers to update the subscription.

## Related pages

- [Servers and links](../concepts/servers-and-configs.md)
- [Hosts](../reference/hosts.md)
- [Inbounds and links](../reference/inbounds.md)
