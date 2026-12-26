# Subscription link

Every account has one link. The app of the customer reads its connections from it, so you can change servers without sending anything new.

## What the link gives

| Opened in | Result |
|---|---|
| A VPN app | All connections of the zone of the account, with the name, data and end date of the service |
| A browser | A page «اشتراک من» (my subscription) with the status, time left, usage, QR code and the button «کپی لینک» (copy the link) |

Older apps cannot show the data and the end date by themselves. For them the first connection in the list is a line of text such as «⛔ منقضی» (expired). It is not a server.

## Which connections are in it

A connection appears when all of these are true:

- its link is enabled on the **Inbounds** page;
- **Accounts on** is on for its inbound, and its host is enabled;
- its host is in the zone of the account;
- its inbound is on in x-ui, or the link has **Fixed values**;
- the link has no problem. The list of links says what is wrong;
- **Develop (test only)** is off.

## Options for testing

Add these to the end of the link, for example `?plain=true`. They are for you, not for customers.

| Option | What it does |
|---|---|
| `plain=true` | Shows the connections as readable text |
| `develop=true` | Adds the connections marked **Develop (test only)** |
| `address=` | Puts one address in all connections, to test it |
| `resolve=true` | Replaces domains with their IP address |
| `q=` | Keeps only the connections that match the text, also in values that come from x-ui |
| `info=true` or `info=false` | Adds or removes the text line at the start |

## Rules and limits

- The link is a key. Whoever has it can use the service. If it is shared, replace it: in the bot with «🔗 تعویض لینک اشتراک», or in the panel in the account. The old link then says the account is not found.
- Apps read the link again every 12 hours by default. After a change of servers, ask the customer to update the subscription in the app.
- An account that is off keeps its link, and the link shows the status, but the servers refuse the connection.
- The link starts with **Subscription Base URL** from **Settings**. If that address is wrong, no customer can connect a new device.
- The name in the app is the customer's own name for the service, or else the name of the plan.
- The support button opens the address `SUBSCRIPTION_SUPPORT_URL` from the `/opt/elora/.env` file, or the customer bot if that is empty.

## Related pages

- [Inbounds and links](inbounds.md)
- [Accounts](accounts.md)
- [Servers and links](../concepts/servers-and-configs.md)
- [Help a customer](../how-to/help-a-customer.md)
