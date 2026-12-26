# Activity log

Date: 2026-12-25. Status: approved by the owner on 2026-12-25.

## Intent

One searchable record, in the panel, of what happened: purchases, money, service changes, panel actions, scheduled work, and what customers do in the bot. It replaces the copies of events sent to the admin's Telegram. Telegram keeps only what needs the admin to act.

**Assumption to confirm** (inferred, not stated by the owner): the purpose is to find out later exactly what happened with a customer, an order or a payment, without scrolling through Telegram.

## Goals

- Every event that is copied to the admin today is in the log, whether or not the customer's own message was delivered.
- An event and its log entry are saved together: neither exists without the other.
- Every use of the customer bot is recorded, with its result.
- Every panel action that changes something is recorded, with who did it.
- An operator finds an entry by customer, event, date, who did it, order, payment or account number, or words.
- Old entries are deleted every day, by periods set in the panel.

## Non-goals

- The four extras the owner was offered and did not pick: a timeline on the customer page, export, failed panel logins, a daily summary.
- More panel users. There is one panel login, so every panel action shows that name.
- Recording what was only viewed in the panel, each traffic sync, or each message sent to a customer (Notifications already has those).
- Filling the log with events from before it was installed. It starts empty; old orders, payments and transactions stay in their own pages.
- A separate logging service, live updates, or editing and deleting single entries.

## What would make this a failure

- A purchase or top-up fails because its log entry could not be written for a reason of the entry's own, such as a text that is too long.
- A password, bot token, subscription link or x-ui credential is in the log.
- The cleanup deletes too much because a setting is missing or wrong, or touches orders, payments or transactions.
- A new feature changes data and nobody notices that it is not logged.
- The admin stops hearing about a top-up to approve or a failure.

## Approaches

| Approach | Trade-off |
|---|---|
| **A. Record at the source (picked by the owner)** | The entry is written in the same save as the change, so it shows what really happened, including scheduled jobs. Touches the most code, including money code. |
| B. Record only at the edges | Smallest change, but shows attempts, not results, and misses scheduled jobs. |
| C. Record every database change automatically | Misses almost nothing that is saved, but does not say why, is hard to read, and could copy secrets. |

## What stays in Telegram

Decided by the owner: only important things. These stay, and are also logged:

| Message | Why |
|---|---|
| Top-up request with receipt and buttons | The admin must decide |
| Customer cancelled a top-up | An open card is no longer valid |
| Top-up card could not be posted | The admin must look in the panel |
| Top-ups waiting over 3 hours | The admin must decide |
| Servers full for a paid order | The admin must add capacity |
| Order processing failed | Money was taken, nothing delivered |
| Free test failed | Something is broken |
| Balances do not match, or paid orders that cannot be delivered | The books need a look |
| The channel membership check fails | Customers are locked out |

These stop: the copy of every customer notice (`send_to_admin`: purchases, completions, cancellations, refunds, balance changes, reversals, expired accounts) and the notice of a successful free test.

What the admin asks for in Telegram (reports, campaign and auto message test sends) is not a notification and does not change.

`send_to_admin` is removed from the code, the notification job and the schemas. Its database column stays unused, so this release deletes no data; a later one can drop it.

## What an operator sees

A new menu item, **Activity Log**, in the last menu group, above Settings.

```
Activity Log
[ Search words          ] [ Customer v ] [ Event v ] [ Filters ]
Business events | Bot activity | All             Last 30 days

Time              Customer      Event              Details                 By
2026-01-04 14:02  Sara (@s_x)   Order paid         Order 812, 1 month      Customer
2026-01-04 14:01  Sara (@s_x)   Button             buy_service_step_2:4:0  Customer
2026-01-04 13:50  Ali           Top-up approved    Payment 340, 200,000    admin
2026-01-04 13:47  Reza          Account expired    Account 77, time is up  System
                                                    [ Load older ]
```

- **Filters:** customer, event, who did it (customer, admin, system), result (done, refused, failed), order number, payment number, account number, start and end date.
- Opens on business events of the last 30 days, newest first. A search by order, payment or account number with no date looks at everything.
- A row opens its details: all fields, and for an edit the old and new values.
- "Load older" loads the next 50. There is no total: counting a large log is slow and nobody needs the number.
- Times and dates look as on the other panel pages. The panel stays English; names keep their own script.
- In **Settings**, a tab **Activity Log** has two numbers: days to keep bot activity (default 90) and days to keep business events (default 730). 0 keeps forever; otherwise 7 to 3650.

## What is recorded

Two kinds, because they differ in volume and in how long they matter:

- **`event`** (business): something changed or failed.
- **`bot`**: one use of the customer bot.

### Business events

One entry per thing the action changed, not per database row. Names are `subject.verb`:

| Area | Actions |
|---|---|
| Orders | `order.created`, `order.edited`, `order.paid`, `order.completed`, `order.canceled`, `order.refunded`, `order.refused` (a customer's purchase that was turned down, with the reason), `order.failed`, `order.waiting_capacity` |
| Payments | `payment.created`, `payment.paid`, `payment.edited`, `payment.canceled`, `payment.verified`, `payment.unverified`, `payment.reversed` |
| Top-ups | `topup.submitted`, `topup.approved` (submitted and final amount, bonus), `topup.rejected`, `topup.canceled`, `topup.card_failed`, `topup.waiting` |
| Balance | `balance.adjusted` (by hand), `balance.bonus` (by hand), `balance.reward` (club and invitations), `ledger.mismatch` |
| Customers | `customer.registered`, `customer.edited`, `customer.banned`, `customer.unbanned`, `customer.deleted` |
| Accounts | `account.created`, `account.edited`, `account.extended`, `account.expired` (time or traffic), `account.enabled`, `account.disabled`, `account.renamed`, `account.link_replaced`, `account.traffic_reset`, `account.deleted` |
| Discounts | `discount.created`, `.edited`, `.paused`, `.resumed`, `.deleted`, `.code_saved` |
| Messages | `campaign.created`, `campaign.canceled`, `auto_message.edited`, `notification.created` (by an admin only), `.edited`, `.deleted`, `.approved`, `.declined` |
| Setup | `service.*`, `host.*`, `zone.*`, `inbound.*`, `inbound_config.*`, `payment_account.*` (`created`, `edited`, `deleted`, `copied`), `inbound.clients_deleted`, `settings.edited` |
| System | `admin.signed_in`, `system.restarted`, `bot.check_failed`, `log.cleaned` |

Rules:

- An action whose status changes in one step gets the entry for the result only: an order created already paid is `order.paid`.
- **An action that changes two things gets an entry for each:** a paid payment that also pays an order is `payment.paid` and `order.paid`; a refund that turns the service off is `order.refunded` and `account.disabled`.
- **Deliveries save in several steps, and that stays so.** Each entry goes with the save it describes. A new purchase is `account.created`, then `order.completed`. A renewal is `account.extended`, then `order.completed`; resetting its traffic is part of the renewal and has no entry of its own.
- **Bulk changes save one at a time**, so each has its own entry: `account.extended` per account, `settings.edited` per key that really changed. Campaigns and bulk notifications save once and get one entry with the count.
- The free test is an ordinary order; `order.paid` and `order.completed` say so in the summary. Today it sends a separate notice only because it costs nothing, so an order paid with 0 is logged too.
- **A stuck order is reported once, then at most once a day** while it still fails, in Telegram and in the log. Today the job runs every minute and sends the alert each time, up to 1,440 a day for one order. The last `order.failed` entry of that order says when it was last reported. The other alerts keep their limits, and each one sent is one entry.

### Bot activity

One entry per message or button tap in the customer bot:

| Action | Recorded |
|---|---|
| `bot.start` | `/start`, and whether it came with an invitation (inviter's ID) or a discount code |
| `bot.command` | the command name |
| `bot.menu` | which menu button, by its caption |
| `bot.button` | the button's name and, from a list kept per button, its plan, account, order or payment number. A button not on the list is recorded by name only if the name is known, else as "unknown": the "replace link" button carries part of an account UUID, which may be all digits, and button data can be forged |
| `bot.text` | that a text was sent, **not the text** |
| `bot.file` | the type only (photo, document, contact, ...) |

- Each has the **result**: done, refused (banned, not in the channel, or a purchase turned down) or failed (the error's class name, never its text), and the **step** the customer is at afterwards, such as entering an amount.
- Many handlers catch their own errors and tell the customer to try again. They, and the check at the entrance, must report their result, or a crashed purchase would show as done.
- Usage by the admin's own Telegram account is recorded with "admin" as who.
- The payment bot's taps are not recorded: its decisions are business events, with the admin's Telegram ID. A stranger who writes to it is ignored, as today.

### Never recorded

Passwords, tokens, x-ui credentials, private keys, subscription links, account UUIDs, receipt files, bank card numbers, typed message text, IP addresses.

An edit records old and new values only for fields on a list kept per subject, for example price, status, dates, limits. Any other changed field is recorded by name only. For a setting only its key is recorded. Request bodies are never stored.

## How it works

### Storage

One table, `activity_log`, in the existing database:

| Column | Notes |
|---|---|
| `id` | big integer |
| `created_at` | naive UTC, like the other tables |
| `kind` | `event` or `bot` |
| `action` | from the table above |
| `actor_type`, `actor_name` | `customer`, `admin` or `system`; the panel username, Telegram ID or job name |
| `user_id`, `user_name` | the customer; **no foreign key**, and the name as it was, so the entry survives a deleted customer. For a chat that is not a customer yet, only `telegram_id` |
| `telegram_id` | |
| `order_id`, `payment_id`, `account_id` | no foreign keys, for the same reason |
| `amount` | Toman, signed as it changes the balance |
| `result` | `ok`, `refused`, `failed` |
| `summary` | one English line, up to 500 characters |
| `details` | JSON: old and new values, reason, step, counts |
| `search_text` | words to search: summary, reason, customer name and Telegram username. Lower case, punctuation as spaces, Persian and Arabic forms of the same letter and digit made equal |

Indexes: `(created_at, id)`, `(kind, created_at, id)`, `(action, created_at)`, `(user_id, created_at)`; `order_id`, `payment_id` and `account_id` where not null; and a PostgreSQL full-text index (`simple`) on `search_text`.

Search matches the start of words, all of them, in any order. It uses the text search built into PostgreSQL, so nothing has to be installed on the live server. It does not find the middle of a word. On SQLite (tests) it falls back to `LIKE`.

Paging continues from the last row's `(created_at, id)`, so page 100 is as fast as page 1.

### Writing business events

A new feature folder `src/activity/`, with one function that adds an entry to the caller's session and **never commits**. Each action calls it before its existing commit. Functions shared by several actions, such as the account update used by a panel edit, a bulk extend and a renewal, do not guess: the caller, which knows the action, adds the entry first. The same goes for `create_transaction`, which commits.

- It cannot fail on content: it cuts long text and converts values that JSON cannot hold. The table has no constraint a value could break. This matters twice, because the money code reads an `IntegrityError` as a reserve or duplicate request conflict.
- A database failure while saving still fails the whole action. That is the point of approach A.
- Failures and refusals are recorded after the rollback, in a session of their own. That write is best effort: it must not hide the first error.
- It is not placed in the shared notice function or the notification job: those run after the commit, and errors there are swallowed.

**Who did it.** The panel's login check puts the username on the database session, which the endpoint shares. The bot sets the customer or admin for the duration of one update. Anything else is "system", with the job's name. Both ways were tried in a small test on 2026-12-25 and work with the installed versions. Service functions keep their signatures.

### Writing bot activity

TeleBot's class middleware, on the customer bot only. TeleBot tells it only about errors a handler did not catch, so handlers that catch their own set the result on the update. It writes after the handler has run, so a new customer already exists, with the time the update arrived. It is best effort: an error in it is logged to the server log and the customer notices nothing.

Turning it on changes one thing in TeleBot: an error in a handler is then logged by TeleBot itself instead of reaching the polling loop. The existing redaction of bot tokens covers that log.

### Reading

`GET /api/activity` with the filters above, for a signed-in admin. `GET` and `PUT /api/activity/settings` for the two periods. There is no endpoint that writes or deletes entries. The settings keys are left out of the general settings list, as the invitation settings are.

### Cleanup

A scheduled job, every day at 03:30 Tehran time.

- It reads the periods from the database on each run, so a change needs no restart.
- A missing value uses the default. A value that is not a number, negative, or between 1 and 6 also uses the default and is reported in the server log. Nothing is ever deleted that is younger than 7 days.
- It deletes in batches of 5,000 with a commit after each, so it never holds a long lock.
- It touches only `activity_log`, and records `log.cleaned` with the counts when it deleted something.
- It is registered like the other jobs, so it does not run in check mode.

### Staying complete

A test lists every API route that changes data and fails when one is neither known to write an entry nor on a short list of exceptions with a reason. A second test does the same for scheduled jobs. So a new feature cannot be added without deciding what it logs.

## Constraints

- Python 3.9, Pydantic v1, SQLAlchemy 2.0, MUI 5. No new dependency.
- One new Alembic revision, for a new table only: safe on a live database.
- `src/activity/` must not import `src.telegram` or `src.app` (import cycle), and must not be under `src/telegram/`, where every file is loaded as a handler.
- Tests create only the tables they need. The shared test helpers must add `activity_log`, or every money test fails.
- Every existing money, race and bot test stays green. Tests that expect the Telegram copies change with them.
- Help in English and Persian: a new page for the Activity Log, and the top-up page if its text mentions the copies.
- A security review before merge: this touches money, sign-in and Telegram handlers.
- The repository is public: no real names or figures in tests, help or examples.

## Calls made while writing

Not discussed with the owner; to check while reading.

1. A customer's cancelled top-up stays in Telegram, because the open card is no longer valid.
2. Successful panel sign-ins are recorded. Failed ones are not: they were an extra.
3. Deleting a customer keeps their entries, with the name, until the cleanup.
4. The smallest period is 7 days, and 0 means forever.
5. The old bonus rule history (`bonus_audit_log`) stays as it is; new changes are in both.
6. Entries are in English, like the panel.
7. IP addresses are not recorded.
8. The alert for a stuck order is limited to once a day. This changes an alert that stays in Telegram.
9. The cleanup runs at 03:30 Tehran time, and the hour is not a setting.

## Order of work

Each step can be merged alone, and Telegram goes quiet only when the replacement is in place:

1. The table, the writing function, who did it, reading, and the cleanup.
2. Money: orders, payments, top-ups, balance.
3. Everything else: accounts, customers, setup, jobs, sign-in, and the completeness tests.
4. Bot activity.
5. The panel page, the settings tab and the help.
6. Stop the Telegram copies.

All six go out in one release.

## Left to the builder

Exact column lengths, the wording of summaries, which fields each subject lists, how the panel page is split into components, and test layout.

## After admin accounts were merged

Admin accounts (`2026-12-25-admin-accounts-design.md`) landed on `main` while this branch was open. What changed here:

- The page, its settings and its API are for owners, like Settings and the admins' own activity.
- An admin's entries carry their username, in the bots too.
- The table `admin_audit_log` stays: sign-in limits depend on it, and nothing deletes it. Changes to admins are recorded only there. Sign-ins, settings, bank accounts and order edits are in both.
- The alert **Customer messages** left My profile: the copies it switched are gone. Its column stays.
- Times follow the admin's zone and calendar; the day filters are days of Tehran.
