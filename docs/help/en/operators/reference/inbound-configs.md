# Inbound Configs

An inbound config is one line in the customer's app: an address and the settings to connect to an inbound. One inbound can have several configs, for example with different addresses. The **Inbound Configs** page is where you write them.

## Fields

| Field | Meaning |
|---|---|
| **Remark** | The name the customer sees in the app |
| **Inbounds** | The inbound this config connects to |
| **Address** | The domain or IP the app connects to. Do not leave it empty |
| **Port** | The port the app connects to |
| **Request Host** | The host header, for example for a CDN |
| **SNI** | The server name used in TLS or REALITY |
| **Path** | The path, for example of a Websocket |
| **PBK**, **SID**, **SPX** | The public key, short ID and spider path. Used only with REALITY |
| **ALPN** | The allowed HTTP versions |
| **Security** | TLS, REALITY or None |
| **Finger Print** | The browser the app imitates |
| **Network** | The transport, for example Websocket, TCP or gRPC |
| **Domain** | A note. It is required, but the app does not receive it |
| **Type** | A note. Links are always VLESS |
| **Enable** | Off hides the config from the subscription |
| **Develop** | On hides the config from customers, so you can test it first |

## Actions

**New inbound config** at the top of the page adds a config. The **Inbounds** list above the table shows the configs of one inbound. In the ⋮ menu of each row:

- **Edit** changes the fields.
- **Copy** makes a copy with **Develop** on, so customers do not see it yet.
- **Delete** removes the config from the subscription.

## Rules and limits

- Only owners can open this page.
- A customer gets a config only if the config, its inbound and its host are on, **Develop** is off and the host is in the zone of the account.
- The values must match the inbound in 3x-ui. Elora does not check them.
- Links are made for VLESS only. A config for a VMESS, Trojan or Shadowsocks inbound does not work.
- To test a config with **Develop** on, add `?develop=true` to the end of a subscription link and open that link in your app.
- Customers see a change after their app updates the subscription.

## Related pages

- [Add a server](../how-to/add-a-server.md)
- [Inbounds](inbounds.md)
- [Subscription link](subscription-link.md)
