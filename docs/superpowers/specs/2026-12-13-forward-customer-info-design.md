# Forward a customer message, get a customer report (approved 2026-12-13)

**Intent:** the admin forwards a customer's message to the bot and sees who they are while answering support.

**Approaches:** (a) revive and enrich the existing forward handler — picked, smallest, no new UI; (b) a `/customer` command — extra typing; (c) panel page — leaves Telegram.

**Design**
- Only `TELEGRAM_ADMIN_ID` (not the username, which can be re-claimed).
- Any message type. `ForwardFilter` gets registered (today the handler never fires).
- One HTML message: name, username, chat id, joined, balance, banned/disabled, invited by, friends invited, orders count, spent, paid, bonus, last purchase, active accounts (max 10 listed, rest counted).
- Numbers come from `users.service.attach_user_stats`, so they match the panel.
- Hidden forward identity: say so, never match by name. Unknown sender: say not a customer.
- All customer-controlled text is HTML-escaped.

**Non-goals:** name search, action buttons, telebot upgrade.
