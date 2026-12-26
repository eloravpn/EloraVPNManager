# Let old links follow x-ui

Links from older versions of Elora have fixed values. Switch them, and they take their values from x-ui, so a change in x-ui reaches customers without work in Elora.

## Before you start

- Only owners can do this.
- You do not have to switch. Links with **Fixed values** keep working as they are.
- The change cannot be undone. Start with one link that you can test yourself.
- **x-ui state** of the inbound must be **OK** on the **Inbounds** page.

## Steps

1. Open **Inbounds** and choose **Links** in the ⋮ menu of an inbound.
2. Press **Switch to x-ui** on a link with the mark **Fixed values**.
3. Compare **Now** and **After**. The line below them says which values stay as the link's own, because they differ from x-ui.
4. Press **Switch 1 link**.
5. Update the subscription in your own app and connect with this link.
6. For all other links of a server, open **Hosts** and choose **Switch links to x-ui** in the ⋮ menu of the host. Compare the links, then press the button with the number of links.

## Check that it worked

- The mark **Fixed values** is gone.
- A customer sees the same lines in the app after the next update of the subscription, and can connect.

## If something goes wrong

- **A link says "Stays as it is".** The reason is beside it. This link is not switched, and customers keep it as before.
- **"Something changed. Check the links again."** Someone edited a link, or Elora read new values from x-ui meanwhile. The new list is on the screen. Compare it again.
- **A value stays as the link's own, but it is old.** Switch the link, then edit it and empty that field. It then comes from x-ui.
- **A switched link does not connect.** Edit it and fill in the value that is different from before, for example **Address** or **SNI**.

## Related pages

- [Inbounds and links](../reference/inbounds.md)
- [Hosts](../reference/hosts.md)
- [Servers and links](../concepts/servers-and-configs.md)
