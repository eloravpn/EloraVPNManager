# Admin accounts, roles and preferences

Status: approved on 2026-12-25. Base: `main`.

Items marked **[call]** were chosen by the designer, not asked for. They were approved with the design.

## Why

Elora has one admin login, stored in `.env`. Changing its password means editing a file on the server and restarting. The bot knows one admin, `TELEGRAM_ADMIN_ID`. Everyone who helps run the business must share that login, so nobody can see who did what, and one person's access cannot be removed.

The owner of the product asked for admin users that are managed in the panel (password, name, email, bot ID), each with a profile and preferences such as time zone and language, built securely.

## Goals

- Several admins, each with their own login, managed in the panel.
- Two roles: **owner** and **admin**.
- Each admin edits their own profile, password, Telegram link and preferences.
- Disabling an admin or changing a password takes effect at once, in the panel and in the bot.
- Every action on money shows which admin did it, whether it came from the panel or the bot.

## Non-goals

- A translated panel. The panel stays English and left-to-right (`panel/PRODUCT.md`). A Persian right-to-left panel is a separate project.
- Sending email. The product cannot send any. An email address is contact information only, so there is no "forgot password" email.
- More roles, or permissions per page.
- Two-step login and single sign-on.
- Changing who the public support contact is. `TELEGRAM_ADMIN_USER_NAME` stays a bot setting.

## Must not happen

- The old `.env` password still works after the owner changed their password.
- Everyone is locked out with no way back.
- A mistyped or forged Telegram ID gains the power to approve payments.
- An admin reaches owner powers through the API although the panel hides them.
- Old payments lose the name of who handled them.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **1. Separate admin accounts in the database (chosen)** | Most work, and everyone signs in once more. Full control from the panel, immediate sign-out, clean separation from customers. |
| 2. The same, but the `.env` login stays a permanent master owner | Less work and no lockout. But that password cannot be changed in the panel, and anyone who reads the file has full control. |
| 3. A role switch on customer records | Reuses a table, but one mistake on a customer page could hand out admin power. |

The product owner picked approach 1, and the owner + admin roles.

## Roles

| Area | Owner | Admin |
|---|---|---|
| Own profile, password, Telegram link, preferences | yes | yes |
| Customers, accounts, orders, payments, transactions, reports | yes | yes |
| Services, discounts, notifications, campaigns, auto messages | yes | yes |
| Bot: receipts, notification approval, `/admin` reports | yes | yes |
| Read the zone list (account forms and the dashboard need it) | yes | yes |
| Read the list of payment accounts (payment forms need it) | yes | yes |
| Change zones | yes | no |
| Hosts, inbounds, inbound configs and `/middleware/*`: read and change | yes | no |
| Settings (`/settings*`), invite settings (`/referral/settings`), `/restart` | yes | no |
| Change payment accounts and bonus rules, in the panel and in the bot | yes | no |
| Manage admins, see the activity log | yes | no |

- **[call]** Hosts and inbounds are owner-only even for reading, because the answers contain the username and password of the x-ui servers (`HostResponse`, also nested in `InboundResponse`). Only the server pages use them.
- **[call]** Payment accounts are owner-only to change. They hold the card numbers customers pay to, so a stolen admin login could redirect money.
- The auto-message and invite-campaign pages read some settings. Where an admin needs such a value, a narrow read-only answer is added. The settings list itself is never opened to admins.
- `POST /monitoring-results/` stays open to any signed-in admin.

The server enforces every row. The panel also hides menu items and routes, for convenience only. A test walks all routes of the app and fails when a route is in neither the public, the any-admin nor the owner-only list, so that a new route cannot be forgotten.

## Data

One new Alembic revision. No existing revision changes.

**`admin`**

| Column | Rules |
|---|---|
| `id` | primary key |
| `username` | 3 to 64 characters: letters, digits, `.`, `_`, `-`. Unique without regard to case (unique index on `lower(username)`). Never changes and is never reused. |
| `hashed_password` | bcrypt, through the existing `passlib` context |
| `role` | `owner` or `admin`, with a check constraint |
| `enable` | not null, default true |
| `must_change_password` | not null, default false |
| `session_version` | integer, not null, starts at 1 |
| `full_name` | up to 128, optional |
| `email_address` | up to 254, optional, unique without regard to case |
| `phone_number` | up to 32, optional |
| `telegram_id` | BigInteger, unique, null when not linked. Check: greater than 0. |
| `telegram_username` | shown in the panel only, never used for a decision |
| `time_zone` | IANA name, default `Asia/Tehran` |
| `date_format` | `gregorian` or `jalali`, default `jalali`, because the main tables show Jalali dates today |
| `language` | `en` or `fa`, default `fa`, the default of the help pages today |
| `start_page` | a page of the menu, default `dashboard` |
| `rows_per_page` | one of the sizes the tables already offer, default 10 |
| `alert_receipts`, `alert_messages`, `alert_system` | not null, default true |
| `last_login_at`, `created_at`, `modified_at` | naive UTC, as elsewhere |

The first owner's username is copied from `SUDO_USERNAME` even if it breaks the character rule, so that old records keep matching.

There is no delete, in the API or the panel. Admins are disabled. Payments, transactions, campaigns and discounts store the username as text, so a reused name would claim someone else's history.

**`admin_link_code`**: `id`, `admin_id`, `code_hash` (SHA-256), `expires_at`, `used_at`.

**Existing tables.** `payment` gets `reviewed_by` (username, up to 128, nullable), written on approval and rejection from the panel and the bot. `bonus_audit_log` gets `admin_username`, nullable. Old rows stay as they are.

**`admin_audit_log`**: `id`, `created_at`, `actor_id` (null for the server command and for unknown usernames), `target_id`, `action`, `details` (JSON with old and new values), `ip`. It records:

- sign-in, and the moment a login becomes throttled
- admin created, edited, enabled or disabled, and role changes
- password changed or reset (never the password or its hash)
- Telegram linked or unlinked, with the Telegram ID. Old top-ups store only that ID, so this keeps them traceable.
- settings changed, by key name only, because values include bot tokens
- payment account created, edited or deleted, with the old and new card or account number
- order edited, with the old and new values. Today `PUT /orders/{id}` can change a price and drops the admin's name.

Rows are never changed or deleted by the app.

## Signing in

- `POST /api/admin/token` keeps its address and form. It looks up the admin in the database.
- An unknown username runs a dummy bcrypt check. Unknown, wrong password and disabled all give the same 401 text.
- The token carries the admin's `id`, the `session_version` and the expiry. It carries no role. Lifetime stays `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (24 hours).
- Every request loads the admin and refuses unless it is enabled and the version matches. The role comes from the database, so a role change works at once.
- Tokens from before this change have no version and are refused. Everyone signs in once more.
- `session_version` goes up when: the password changes or is reset, the admin is disabled, or "Sign out everywhere" is used. After changing their own password the admin gets a new token, so the current browser stays signed in.
- `Admin.get_current` stays the dependency of existing routes and still offers `.username`. `Admin.get_owner` is new and answers 403 for an admin.
- While `must_change_password` is set, every route except reading one's own profile and changing one's own password answers 403 with the code `password_change_required`. The panel then shows only the change-password screen.

**Guessing passwords.** After 5 wrong passwords for one username from one address, further tries wait 30 seconds, doubling up to 15 minutes. A second, higher limit counts one username across all addresses (50 in 15 minutes), because on an install without a proxy the caller can forge the forwarded address. So that a stranger cannot use it to keep an owner out, this second limit does not apply:

- to an address from which that admin signed in during the last 30 days (from the activity log)
- while the admin has a temporary password (`must_change_password`), which is random and cannot be guessed. This is what makes recovery work during an attack.

The first limit always applies. The answer is 429 with `Retry-After`, and it is the same for usernames that do not exist. A correct sign-in clears the counter for that username and address. Counters live in memory with a size limit: the app runs as one process (`workers=1`), and a restart clearing them is acceptable. Asking for the current password again uses both limits, counted apart from the sign-in page: a stolen session must not be able to guess the password from many addresses, and a stranger cannot use this limit up.

**Passwords.** At least 12 characters and at most 72 bytes (bcrypt ignores the rest, so longer ones are refused with a clear message), not equal to the username, and not in a short built-in list of common passwords. No forced mixture of character types and no expiry.

**Ask for the current password again** for: changing one's own password, creating a Telegram link code (one's own or another admin's), creating an admin, resetting someone's password, changing a role.

## First owner and recovery

- At startup, before the bots start, if the `admin` table is empty and `SUDO_PASSWORD` is valid under today's rule, create an owner from `SUDO_USERNAME` and `SUDO_PASSWORD`. Take `telegram_id` from the `TELEGRAM_ADMIN_ID` setting when it is above 0. Two starts at once must not create two owners.
- This also runs in check mode (`ELORA_CHECK_MODE`), because the update command checks a new version that way.
- The password length rule is not applied to this copy. A password over 72 bytes cannot be copied: startup logs what to do and creates nobody.
- If no owner can be created (login disabled, or the password is too long), the bot keeps treating `TELEGRAM_ADMIN_ID` as an owner while the `admin` table is empty, so receipts still arrive. Panel sign-in stays disabled, as today.
- Once any admin exists, `SUDO_USERNAME` and `SUDO_PASSWORD` are ignored for ever. If they are still set, the log says at startup that they can be removed. `.env` files are never edited by the app.
- The `TELEGRAM_ADMIN_ID` setting is ignored after that too. Its field leaves Settings > Telegram Bot, which points to the profile instead, and the settings API refuses the key.
- **Recovery**, run on the server: `elora reset-owner <username>` for Docker, `python -m src.admins.reset_owner <username>` for installs made by `install.sh`. For an existing admin it sets a random temporary password, makes them an enabled owner, signs out all their sessions and removes their Telegram link. Without any admin of that name it creates the owner. If the table was empty, it also copies `TELEGRAM_ADMIN_ID`, so the bot keeps its admin. It prints the password once and writes an audit row. The limit across all addresses does not block the temporary password (see Guessing passwords).
- The command must not start the web app, the jobs or the bots.
- Restoring a backup also restores the admins and passwords of that time. `docs/deployment/backups.md` says so.

## Rules that protect owners

- The last enabled owner cannot be disabled or made an admin. The check locks the owner rows, so that two owners demoting each other at the same moment cannot leave none.
- Nobody disables themself or changes their own role.
- An owner resetting another admin's password sets a temporary one, generated by the server and shown once. It sets `must_change_password`. It also removes their Telegram link: whoever knew the old password may have linked their own account.

## API

All answers use a response schema without the password hash. Updating a profile and managing an admin use separate request schemas that refuse unknown fields, so a profile update can never carry `role` or `enable`.

| Route | Who | Does |
|---|---|---|
| `POST /admin/token` | public | sign in |
| `GET /admin/me` | any | profile, role, preferences |
| `PUT /admin/me` | any | name, email, phone, preferences |
| `POST /admin/me/password` | any | change password, returns a new token |
| `POST /admin/me/sign-out-everywhere` | any | end all sessions |
| `POST /admin/me/telegram-link` | any | create a link code |
| `DELETE /admin/me/telegram-link` | any | unlink |
| `GET /admins/`, `GET /admins/{id}` | owner | list, one |
| `POST /admins/` | owner | create, returns the temporary password once |
| `PUT /admins/{id}` | owner | name, email, phone, role, enabled |
| `POST /admins/{id}/reset-password` | owner | returns a temporary password once |
| `POST /admins/{id}/telegram-link` | owner | link code to hand to that admin |
| `DELETE /admins/{id}/telegram-link` | owner | unlink |
| `GET /admins/activity` | owner | activity log, paged, filter by admin |

A duplicate username, email or Telegram ID answers 409. Note that the app's 404 handler replaces the detail of every API 404, so the panel must not rely on it.

## Telegram

**Linking.** The profile page creates a code: 128 random bits, valid for 10 minutes, usable once, only the hash stored. A new code cancels the earlier ones. The page shows `https://t.me/<BOT_USER_NAME>?start=link_<code>`.

- The bot accepts the code only in a private chat, and before the channel-membership check, so that an admin does not have to join the customer channel.
- The Telegram account that opens the link becomes that admin's `telegram_id`. An account that is already linked to another admin is refused.
- The bot confirms and names the admin. It also tells them to open the payment bot once, because a bot cannot write to someone who never started it. The profile page shows that link too.
- After a link is made or removed, that admin (on the old account too) and all linked owners get a bot message about it. This alert cannot be switched off.
- Wrong, used and expired codes get the same answer. Codes never appear in logs.
- No bot configured: the page says so and offers no code.

This replaces typing a number. A mistyped number would give a stranger the power to approve payments.

**Who is an admin.** Every check asks the database for an enabled admin with that `telegram_id`. The only exception is the empty table described under First owner. These places copy the ID at import today and all change: `src/telegram/admin/admin_handlers.py`, `src/telegram/topup/handlers.py` (`ADMIN_IDS`), `src/topup/admin.py`, `src/topup/accounts.py`, `src/telegram/utils.py`, `src/campaign/service.py`, `src/jobs/topup_jobs.py`. `src/topup` stays free of Telegram and database lookups of its own: it gets functions in place of the fixed set. An ID of 0 or nothing never matches.

**Alerts.** Each message to "the admin" goes to every enabled, linked admin who has that kind switched on:

| Preference | Covers |
|---|---|
| Payment receipts | receipt cards, customer cancelled, receipts waiting over 3 hours |
| Customer messages | copies of messages sent to customers, new customers and orders |
| System problems | failed jobs, ledger report, channel check failure, a card that could not be sent |

- If nobody would get a receipt alert or a system alert, all enabled, linked owners get it regardless of their preference. A payment must not wait unseen.
- One admin who blocked the bot must not stop the message to the others. Today one failure in `post_card` ends the loop.
- `send_message_to_user` checks the admin ID only to know whether the bot is set up. It must check the bot alone, or customers would get nothing while no admin is linked.
- The campaign and auto-message test goes to the admin who pressed the button. Without a link it says to link Telegram in the profile first.
- The command menus of the payment bot are updated when an admin is linked, unlinked, enabled or disabled, not only at startup. A failure there must not undo the change.

**Two admins, one button.** A top-up can be approved once: the claim is a single conditional update, and the second admin's card changes to "already handled". Approving a customer notification has no such guard. Nothing sends those cards any more (the only call is commented out), so this only concerns old cards still in the chat. Approve and decline get the same kind of claim: only a pending notification can be decided. Sending such cards is not brought back.

**Who approved.** Approvals and rejections, in the bot and the panel, store the admin's username in `payment.reviewed_by`. Approval also passes it as `created_by` to the transaction; the reviewer's Telegram ID stays stored as today. Old rows still show `Telegram <id>`.

## Panel

**My profile** (from the name at the bottom of the sidebar), for everyone:

```
My profile
[ Profile ] [ Security ] [ Telegram ] [ Preferences ]

Preferences
  Time zone         [ Asia/Tehran            v ]
  Dates             ( ) Gregorian  (o) Jalali
  Help language     (o) فارسی  ( ) English
  First page        [ Dashboard              v ]
  Rows per table    [ 10 v ]
  Bot alerts        [x] Payment receipts
                    [x] Customer messages
                    [x] System problems
                                          [ Save ]
```

**Admins** (menu, owners only):

```
Admins                                          [ Add admin ]
Name          Username   Role    Telegram      Last sign-in   Status
Sara K.       sara       Owner   @sara_k       today 09:12    Active
Reza M.       reza       Admin   not linked    never          Must change password
Ali T.        ali        Admin   @ali_t        12 May         Disabled

row menu: Edit · Reset password · Telegram link · Disable
tabs: Admins | Activity
```

- Both work on a phone, like the other pages.
- A temporary password is shown once, with a copy button and the note that it will not be shown again.
- The panel reads `GET /admin/me` at start and keeps role and preferences in the store, not trusted from local storage. The token stays in local storage as today.
- `HttpService` clears local storage and reloads on every 401. A wrong current password therefore answers 400, not 401, so that a typing mistake does not sign the admin out.
- An admin who opens an owner page by its address sees "Only owners can open this page".
- Signing in opens the chosen start page, unless a page was asked for. A start page the role cannot open falls back to the dashboard.

**Time zone and dates**

- The preference changes how single moments are shown: created, paid, expires, last sign-in. The fixed `Asia/Tehran` in `panel/src/utils/index.js`, `pages/campaigns/columns.js`, `pages/reports/Statement.js`, `pages/accounts/usages/Usages.js` and the "Updated" time on the dashboard use it through one shared helper.
- Days stay Tehran days for everyone: dashboard ranges and charts, reports, day filters. Otherwise two admins would see different totals for the same day. **[call]** The day filters use the browser's zone today. They move to Tehran days, with "Tehran days" shown next to them.
- **[call]** A date an admin enters for one moment (paid date, account expiry, discount dates) is read in that admin's zone, so the table shows the day they picked. Today it is read in the browser's zone. The picker keeps its Gregorian calendar.
- When the zone is not Tehran, times carry a short zone label.
- Customer messages, subscription pages and scheduled sending hours do not change.
- The list of zones comes from the browser, and the server checks the name with `pytz`.

**Language** sets the first language of the help pages in the panel. The switch on the help page still works and saves to the profile. The customer guide, opened without a login, keeps its own choice.

## Also to change

- `panel/PRODUCT.md`: the open question about roles, and the sentence that times are always Tehran time.
- `README.md`, `.env.example`, `install.sh`, `deploy/elora` and `docs/deployment/`: the login in `.env` is for the first start only; how to recover. The installers still print the first password and now advise changing it. `install.sh --update` must not warn about a missing `SUDO_PASSWORD` once admins exist, or should say what it is for.
- `docs/help`, in English and Persian: managing admins, my profile, linking Telegram. The pull request check requires it.
- Scripts that sign in with the `.env` login keep working until that owner changes the password.

## Tests

Backend, with in-memory SQLite and only the needed tables:

- first owner: created once, not in a table with admins, invalid passwords, Telegram ID copied
- old `.env` password refused after a change; old tokens refused; sessions end on password change, reset and disable
- throttling, including unknown usernames and forged addresses; an attacked owner can still sign in from a known address and after recovery
- the bot keeps `TELEGRAM_ADMIN_ID` while no admin exists, and only then
- rejections, payment account changes and order edits name the admin
- the route list described under Roles; each owner-only route answers 403 to an admin
- no answer contains a hash, and no admin answer contains host credentials
- last-owner rule, also with two requests at once (on PostgreSQL in CI)
- link codes: expiry, reuse, group chat, account already linked
- bot rights end when an admin is disabled, without a restart
- alerts: preferences, the fallback to owners, one failing recipient
- notification approved twice sends once
- recovery command, and that it starts no bots or jobs

Panel: profile forms, forced password change, owner pages hidden and refused, time helper in two zones and both calendars, day filters staying on Tehran days, a picked date showing as the same day.

The migration is checked by the existing CI on PostgreSQL. As `CLAUDE.md` requires, the change gets a security review before merging.

## Delivery

One release, built in this order so that each step can be reviewed alone:

1. Accounts, signing in, first owner, recovery, roles on the server
2. Telegram: live checks, linking, alerts, approval guard
3. Panel: profile, admins, activity, hidden owner pages
4. Preferences: time, dates, language, start page, rows
5. Help and deployment documents

**Going back.** The Docker update command restores the database and version together. For `install.sh` installs, the older version ignores the new tables and uses the `.env` login again, so `.env` should keep that login until the new version is known to work.

## Left to the builder

File layout inside `src/admins`, component structure in the panel, exact texts, the list of common passwords, page sizes of the activity log, and how the recovery command avoids loading the app (importing `src` builds it today).
