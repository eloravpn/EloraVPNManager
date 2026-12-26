# Hosts

A host is one server that runs the 3x-ui panel. Elora signs in to that panel to add customers, turn them on and off, and read their traffic. The **Hosts** page keeps the sign-in details of every server.

## Fields

| Field | Meaning |
|---|---|
| **Name** | The name shown in the panel |
| **Domain** | The domain of the 3x-ui panel, without `https://`. It must be unique. Never write `localhost`, even if 3x-ui runs on the same server as Elora |
| **Port** | The port of the 3x-ui panel |
| **Type** | The kind of panel. There is one choice: `X-UI-MHSANAEI` |
| **Username**, **Password** | The sign-in of the 3x-ui panel. To use an API token, write `api_token` as the username and the token as the password. The saved password is never shown. When you edit a host, leave the field empty to keep it |
| **IP** | The IPv4 address of the server. It must be unique |
| **API path** | Normally `/panel/api`. If the 3x-ui panel has a secret path, put it first, for example `/secret/panel/api` |
| **Zone** | The zone this server belongs to |
| **Enable** | Off means Elora does not contact this server |
| **Master** | On means Elora uses `https`. Off means `http` |

The columns of the list show the same values. **Modified** is the last change.

## Actions

The **Zone** list above the table shows the hosts of one zone. **New host** at the top of the page adds a server. The other actions are in the ⋮ menu of each row.

- **Test** checks the server step by step and names what is wrong: the address, the port, the certificate, the sign-in, the x-ui version, Xray, the inbounds and the addresses that customers connect to. Each step says **OK**, **Warning**, **Failed** or **Skipped**. It works on a host that is off too.
- **Test connection**, in the form, makes the same check before you save, without the addresses of customers.
- **Edit** changes the fields.
- **Copy** makes a new host with the same inbounds. The copy is off and has an invented domain and IP, and no password, so write the real ones before you turn it on. Links are not copied.
- **Refresh** reads all inbounds of the host from 3x-ui at once. The result is on the **Inbounds** page, in **x-ui state**.
- **Switch links to x-ui** shows all links of the host that have fixed values, and lets them follow x-ui. See [Let old links follow x-ui](../how-to/let-old-links-follow-x-ui.md).
- **Delete** removes the host, its inbounds and their links from Elora.

## Rules and limits

- Only owners can open this page.
- Turn **Master** on whenever the 3x-ui panel has a certificate. With `http` the password travels without protection.
- When a host is off, its links disappear from the subscription of customers. People who are already connected stay connected, and Elora no longer turns them off when their time ends.
- **Delete** does not touch the server. Customers stay on it. To clean it, first use **Delete clients** for each of its inbounds on the **Inbounds** page.
- When you move a host to another zone, the customers of the old zone are removed from it and the customers of the new zone are added.
- When you change the domain, the port or the API path, or turn **Master** off, write the password again. This way a saved password never goes to a new place by itself.
- Elora does not follow the 3x-ui panel to another address, because the password would go there too. If the panel redirects, for example from `http` to `https`, the message says so. Write the final domain and port, and turn **Master** on for `https`.
- The test needs 3x-ui 3.5.0 or newer.
- The addresses of customers are tried from the Elora server. Customers may see something else.

## Related pages

- [Add a server](../how-to/add-a-server.md)
- [Inbounds and links](inbounds.md)
- [Zones](zones.md)
