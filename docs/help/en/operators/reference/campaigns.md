# Campaigns

A campaign is one message to many customers. The **Campaigns** page lists your campaigns and how far each one has gone.

## Columns

| Column | Meaning |
|---|---|
| **Campaign** | The name you gave it. Customers do not see it |
| **Created** | When you sent it |
| **Progress** | Messages sent out of the total. Click the failed number to see those messages |
| **Status** | **Sending**, **Completed** or **Canceled** |

The list refreshes by itself every 30 seconds.

## Audiences

| Audience | Who receives it |
|---|---|
| **All users** | Every customer |
| **Users with an active service** | Customers who have a working service now |
| **Users with a balance** | Customers whose balance is above 0 |
| Expired in the last days | Their service ended in the days you choose and nothing is active |
| Expiring in the next days | A service ends in the days you choose |
| **Never bought** | No purchase so far |
| Bought before, not lately | They bought before, but not in the days you choose |

Only customers who are enabled, not banned and have opened the bot are counted.

## Fields of a new campaign

| Field | Meaning |
|---|---|
| **Campaign name** | A name for you |
| **Audience**, **Days** | Who receives it. Days can be 1 to 365 |
| **Discount offer** | An active or scheduled offer, or **No discount code** |
| **Message** | The text. The editor adds bold text, the place of the name and the code, and more |
| **Photo URL (optional)** | The address of a photo |
| **Buttons** | Buttons under the message, for example to open the buy menu or a link |

`{first_name}` becomes the name of the customer. `{discount_code}` becomes the code; with an offer it must be in the message.

## Actions

- **New campaign** opens the form. **Send test to me** sends the message to your own linked Telegram. **Send** opens a window with the number of customers before anything is sent.
- **Invite friends** sends each customer in the audience you choose their own invite link.
- In the ⋮ menu, **Duplicate** opens a new campaign with the same content. **Cancel campaign** stops the messages that are not sent yet.

## Rules and limits

- Messages go out at about 60 a minute with the default settings of the server.
- A message that has been delivered cannot be taken back.
- The text can have up to 4096 characters, or 1024 with a photo. The form keeps some of that room for each name and code.
- A row can have up to 8 buttons, and a message up to 100.
- The same campaign cannot be sent again within 10 minutes while the first one is still sending.
- A draft is not saved when you leave the page.

## Related pages

- [Send a campaign](../how-to/send-a-campaign.md)
- [Set up Invite Friends](../how-to/set-up-invite-friends.md)
- [Discount Codes](discount-codes.md)
