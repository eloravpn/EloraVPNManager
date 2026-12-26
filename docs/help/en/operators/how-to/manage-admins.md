# Manage admins

Give each person who works in the panel their own login, and see who did what.

## Before you start

- Only owners can open the **Admins** page. Others see "Only owners can open this page".
- Choose the role:

| Role | Can do |
|---|---|
| **Admin** | The daily work: customers, orders, payments, accounts, messages |
| **Owner** | Everything an admin can, and also **Admins**, **Settings**, **Zones**, **Hosts**, **Inbounds**, **Inbound Configs**, bank accounts and their bonus rules |

- Have at least two owners. If one cannot sign in, the other can help.
- An admin is never deleted, only disabled. Old payments and orders keep the username of the person who handled them. For the same reason a username never changes and is never used again.

## Add an admin

1. Open **Admins** and press **Add admin**.
2. Enter a **Username**: 3 to 64 English letters, digits, dots, dashes or underscores. **Name**, **Email** and **Phone** are optional.
3. Choose the **Role**.
4. Enter your own password in **Your password** and press **Add admin**.
5. Copy the **Temporary password** and give it to this person in a safe way. It is shown only once.
6. Press **Done**.

At the first sign-in, the panel asks the new admin to choose their own password. Nothing else opens before that.

## Change an admin

Choose one of these in the row's actions:

| Action | What it does |
|---|---|
| **Edit** | Changes the name, email, phone or role. A new role needs your password and counts at once. |
| **Reset password** | Shows a new temporary password, once. The old password stops working, the admin is signed out everywhere and their Telegram account is unlinked. They link it again from their profile. |
| **Telegram link** | Makes a link that connects this admin's Telegram to the bot. See [Link your Telegram](link-telegram.md). |
| **Unlink Telegram** | Stops the bot's alerts for this admin, and their rights in the bot. |
| **Disable** | Signs the admin out at once. They can no longer use the panel or the bot. |
| **Enable** | Lets a disabled admin sign in again, with the same password. |

You cannot disable yourself or change your own role. Change your own password in [My profile](my-profile.md).

## See who did what

Open the **Activity** tab. It shows sign-ins, changes to admins, and changes to settings, bank accounts and orders, with the time and the IP address. For settings it shows only which ones changed, not their values. Nobody can change or delete these rows in the panel.

What customers do, and all other events of the business, are in the [Activity Log](../reference/activity-log.md).

Who approved or rejected a payment is on the **Payments** page.

## Check that it worked

- A new admin is in the list with the status **Must change password**. After they choose their own password, it becomes **Active**.
- A disabled admin has the status **Disabled**.
- **Last sign-in** shows when the admin last signed in, or **Never**.

## If something goes wrong

- **You closed the window before copying the temporary password.** Choose **Reset password**. It makes a new one.
- **The panel says "At least one enabled owner is needed".** Make another admin an owner first.
- **The panel says "Another admin already has this username".** Usernames of disabled admins count too. Choose another one, or enable the old admin.
- **The panel says "Too many tries".** Wait for the time in the message, then try again.
- **An admin forgot their password.** An owner chooses **Reset password**.
- **No owner can sign in.** Somebody with root access to the server runs this command, with the owner's username in place of `admin`. It prints a new temporary password, makes this admin an enabled owner, signs them out everywhere and unlinks their Telegram.

  ```bash
  sudo elora reset-owner admin
  ```

  Changing the password in the server's `.env` file does not help. That login only creates the first owner.

## Related pages

- [Use your profile](my-profile.md)
- [Link your Telegram](link-telegram.md)
- [Admin commands and notices](../reference/admin-and-payment-bots.md)
- [Verify a top-up](verify-a-top-up.md)
