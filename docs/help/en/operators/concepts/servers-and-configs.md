# Servers and links

Three pages describe your servers: **Zones**, **Hosts** and **Inbounds**. Each one is inside the one before it. Every inbound has its own links.

## The four parts

| Part | What it is | Example |
|---|---|---|
| Zone | A group of servers that a plan can use | Europe |
| Host | One server with a 3x-ui panel | A server in Germany |
| Inbound | One entry on that server | VLESS on port 443 |
| Link | One line in the customer's app | Germany 1 |

## How they work together

- A plan has one or more zones. When an order is delivered, the account gets one of them.
- Elora adds the account to every inbound of every host in that zone. The customer has the same UUID on all of them.
- The subscription link gives the customer all links of that zone. The customer chooses one in the app.
- The traffic of all servers is added together and counted for the account.

Elora does not choose the best server for the customer, and does not move customers when a server fails. The customer picks another line in the app.

## Who does what

You create the server, the 3x-ui panel and the inbound. You write the same details in Elora. After that Elora adds, turns off and removes the customers on the server by itself.

## An example with invented names

The zone Europe has two hosts, Germany and Finland. Each has one inbound. Germany has two links, one with a direct address and one through a CDN. Finland has one. A customer of this zone sees three lines in the app. If you turn the host Finland off, the customer sees two lines after the next update.

## Related pages

- [Add a server](../how-to/add-a-server.md)
- [Zones](../reference/zones.md)
- [Hosts](../reference/hosts.md)
- [Inbounds and links](../reference/inbounds.md)
- [Subscription link](../reference/subscription-link.md)
