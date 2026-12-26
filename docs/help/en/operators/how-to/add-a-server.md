# Add a server

Connect a new server, so that customers of a zone can use it.

## Before you start

- Only owners can add a server.
- Install the 3x-ui panel on the server and create an inbound in it. Write down the ID of the inbound.
- Use a new inbound. If the inbound already has clients with names like `3_ali`, for example from another Elora, this Elora deletes every one it does not know, about a minute after you turn the host on. Never connect one inbound to two Elora panels.
- Know the domain, port, username and password of that 3x-ui panel.
- Decide which zone the server belongs to.

## Steps

1. If you need a new zone, open **Zones**, press **New zone** and set **Max Account** higher than 0.
2. Open **Hosts** and press **New host**. Fill in the sign-in details, choose the **Zone**, turn **Enable** off and **Master** on, then press **Save**.
3. Choose **Test** in the ⋮ menu of the new host. Continue only when no step says **Failed**. If a step says **Warning**, read its reason.
4. Open **Inbounds** and press **New inbound**. Choose the **Host** and write the inbound ID in **Key**.
5. Open **Inbound Configs** and press **New inbound config**. Choose the inbound, write the address and the connection settings, and turn **Develop** on.
6. Go back to **Hosts**, edit the host and turn **Enable** on. Within about a minute all active accounts of the zone are added to the server.
7. Test the config yourself: add `?develop=true` to the end of a subscription link of an account in this zone and open it in your app.
8. When it works, edit the config and turn **Develop** off.
9. For a new zone only: open **Services** and add the zone to the plans that should use it.

## Check that it worked

- The 3x-ui panel shows customers in the inbound, with names like `3_ali`.
- After updating the subscription, a customer of the zone sees the new line in the app and can connect.

## If something goes wrong

- **Address, Port or HTTPS certificate failed.** Check the domain, the port and **Master**, and that a firewall does not block the port.
- **Sign-in failed.** Do what the message says: it names the username or password, the API token, or the path. If the 3x-ui panel has a secret path, put it in **API path**.
- **x-ui version failed.** Update the 3x-ui panel to 3.5.0 or newer.
- **No customers appear in 3x-ui.** Check that **Key** is right, that the host and the inbound are on, and that the zone has active accounts.
- **Customers do not see the new line.** Check that **Develop** is off, and ask them to update the subscription.

## Related pages

- [Servers and configs](../concepts/servers-and-configs.md)
- [Hosts](../reference/hosts.md)
- [Inbounds](../reference/inbounds.md)
- [Inbound Configs](../reference/inbound-configs.md)
