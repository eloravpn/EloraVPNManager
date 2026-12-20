# Customer journey review: findings and phased fixes

Date: 2026-12-19. Status: phase 1 is released in v1.23.0, phases 2 and 3 are merged, not released. Phase 4 is built, not merged into `main`: see [its design](2026-12-20-customer-journey-phase-4.md).
Reviewed at commit `3d7a9b6`. Phases are tracked in [`docs/ROADMAP.md`](../../ROADMAP.md).

Marks: **[call]** = my proposal, open to correction. **[owner]** = decided by the owner. Everything below is a **[call]** unless marked **[owner]**.

## 1. Intent

Walk the bot as a customer (top up, buy, use, renew) and list where they get stuck, get wrong information or get no answer.

**Main conclusion:** the money arithmetic is sound. The weak point is what the customer is told when something is not the happy path. In several cases they have already paid and hear nothing.

**Success means**
- Every customer message and button tap gets an answer.
- Nobody who has paid is left without either a service or an explanation.
- A customer who is short of balance can top up and finish the same purchase without starting over.
- A customer who has already renewed is never told to renew.

## 2. Scope

**In:** the customer Telegram bot, the notices it sends, and the admin actions whose result a customer sees.

**Out**
- Admin panel usability in general, and the x-ui servers themselves.
- Redesign of the invite, discount and automatic-message features. They were reviewed only where they touch buying.
- Top-up refunds and automatic bank verification, already deferred by earlier specs.

**Works today, do not rebuild**
- Double-tap protection on purchase, and refusal when the price changed.
- Balance debit is atomic. A top-up cannot be credited twice: the bot and the panel both claim the payment by its current status (`src/topup/service.py:146`, `src/commerce/service.py:1045`), and a paid payment cannot be edited (`src/commerce/service.py:1164`).
- Top-up bonus on bot approval, one open top-up per customer, duplicate-receipt flag.
- One reserve per service, ownership checks, discount codes and the saved-code reminder.
- Usage and expiry inside VPN apps, through the subscription headers.

## 3. How this was checked

- **R (reproduced):** run with a throwaway script. Bot findings went through the real message dispatcher with a fake network; job findings ran the real job functions on in-memory SQLite.
- **C (read in code):** not run. Reproduce with a failing test before fixing.
- **Not checked:** the live bot, production data, the panel screens. How *often* each problem happens is therefore unknown.

Severity: **High** = money or access affected, or the customer is stuck. **Medium** = confusing or extra work. **Low** = polish.

## 4. Findings

### Top-up (T)

| ID | What the customer experiences | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| T-01 | Sends the receipt more than 15 minutes after starting: no reply, and no payment is recorded. They may already have transferred the money. | R | `src/topup/flow.py:23`, `src/telegram/topup/handlers.py:104` | High | 1 |
| T-02 | Top-up approved in the web panel instead of the payment bot: the bonus is lost. 200,000 with a 10% rule credited 200,000, not 220,000. | R (service code, not the panel form) | `src/commerce/service.py:1037` | High | 1 |
| T-03 | Top-up cancelled in the web panel: the customer is told nothing. | R | `src/commerce/service.py:1072` | High | 1 |
| T-04 | While the bot waits for an amount or a receipt, every menu button and `/help` answers "invalid amount" or "send a receipt". Only cancel or `/start` gets out. | R | `src/telegram/topup/handlers.py:92,130` | High | 1 |
| T-05 | Telegram fails while the bot downloads the receipt: no reply. | C | `src/telegram/topup/handlers.py:110` | High | 1 |
| T-06 | Payment bot not configured: the customer is told the request was submitted, but no admin is alerted. | C | `src/telegram/topup/handlers.py:39` | High | 1 |
| T-07 | Rejected without a reason. The message supports one, but the reject button never asks for it. | C | `src/topup/admin.py:58` | Medium | 2 |
| T-08 | While waiting: no status screen, no way to cancel, no expected review time, and a new request is refused. Admins get no reminder about old requests. | C | `src/telegram/topup/handlers.py` | Medium | 2 |
| T-09 | The bonus rule is not mentioned when choosing an amount. After approval, "bonus: 0" is shown to people who got none. | C | `src/topup/messages.py:42` | Medium | 2 |
| T-10 | An amount such as «۵۰۰ هزار تومان» is refused, and the accepted amount is not repeated back before the transfer. | R / C | `src/topup/bonus.py:38` | Medium | 2 |
| T-11 | Minimum payment and daily limits are stored on payment accounts but neither shown nor enforced. | C | `src/commerce/models.py` | Medium | 2 |
| T-12 | PDF receipts are refused. | C | `src/topup/receipt.py` | Low | 4 |

The panel code never uses the amount the customer entered or their receipt, so an admin deciding there (the only route in T-06) works without either.

### Buying and renewing (B)

| ID | What the customer experiences | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| B-01 | Pays while all servers of that plan are full: balance is taken and they are told the order is paid, then nothing. The order waits, and the admin gets no alert either. | R | `src/jobs/order_jobs.py:82` | High | 1 |
| B-02 | An unexpected error during purchase: no reply, and the second tap is silent too. | C | `src/telegram/user/user_handlers.py:579` | High | 1 |
| B-03 | Not enough balance is a dead end: no price, no missing amount, no top-up button, and the chosen plan is forgotten. | R | `src/telegram/user/user_handlers.py:652` | High | 2 |
| B-04 | After purchase they get "order completed" with no link, end date, buttons or setup help. | R | `src/messages.py:59` | High | 2 |
| B-05 | The confirmation shows only name and price. Missing: duration, volume, device limit, which service is renewed, and balance. | R | `src/telegram/user/messages.py:159` | Medium | 2 |
| B-06 | The "price list" button shows no prices, only directions. | R | `src/telegram/user/user_handlers.py:195` | Medium | 2 |
| B-07 | Up to four messages for one purchase. | C | `src/jobs/order_jobs.py`, `src/commerce/service.py` | Low | 3 |
| B-08 | If every service already has a reserve, the renew list is only a "back" button, with no explanation. | C | `src/telegram/user/user_handlers.py` | Low | 3 |
| B-09 | No online payment. | C | [issue 67](https://github.com/eloravpn/EloraVPNManager/issues/67), [issue 50](https://github.com/eloravpn/EloraVPNManager/issues/50) | Medium | 4 |

### My services (S)

| ID | What the customer experiences | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| S-01 | Renaming a service while a top-up is open: the new name is taken as an amount and refused. A name made of digits would be accepted as the amount. | R / C | `src/telegram/user/user_handlers.py:719` | High | 1 |
| S-02 | Tapping a disabled service shows nothing. | R | `src/telegram/user/user_handlers.py:529` | High | 1 |
| S-03 | After a bot restart, replying with a new name is ignored. Name length is not checked either. | R / C | `src/telegram/user/user_handlers.py:28,695` | Medium | 3 |
| S-04 | No remaining days, remaining volume, device limit or "last updated". Usage syncs every 10 minutes, so "refresh" often looks broken. | C | `src/telegram/user/user_handlers.py:844` | Medium | 3 |
| S-05 | No history of payments, orders or balance changes. | C | — | Medium | 3 |
| S-06 | The QR button keeps spinning after the code arrives. | C | `src/telegram/user/user_handlers.py:745` | Low | 3 |
| S-07 | Reward points are shown with no toman value. | C | `src/telegram/user/messages.py` | Low | 3 |
| S-08 | Free services are not marked as tests, so they get normal renewal treatment. | C | `src/jobs/order_jobs.py:136` | Medium | 3 |
| S-09 | Cannot replace a leaked subscription link. | C | [issue 66](https://github.com/eloravpn/EloraVPNManager/issues/66) | Medium | 4 |
| S-10 | Cannot start a reserve early or cancel it. | C | — | Medium | 4 |
| S-11 | No web page behind the subscription link. | C | [issue 65](https://github.com/eloravpn/EloraVPNManager/issues/65) | Low | 4 |

### Notices (N)

| ID | What the customer experiences | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| N-01 | Already has a paid reserve, yet is told to renew at 3 days and at 80% usage. At the end they get "disabled, buy to renew"; the reserve starts at the next order run. | R | `src/jobs/notification_jobs.py:37`, `src/jobs/account_jobs.py:532` | High | 1 |
| N-02 | Reminders carry only the main menu, not "renew this service". | C | `src/jobs/notification_jobs.py:192` | Medium | 2 |
| N-03 | One time-based reminder only (under 3 days); nothing on the last day. | R | `src/jobs/notification_jobs.py` | Medium | 3 |
| N-04 | If removal of disabled services is switched on (off by default), it happens with no warning. | C | `src/jobs/account_jobs.py` | Medium | 3 |

### Everywhere (X)

| ID | What the customer experiences | Evidence | Where | Severity | Phase |
|---|---|---|---|---|---|
| X-01 | Their Telegram username is still stored on another customer's row: profile, top-up and My Services stop answering. This also hits **existing paying customers** who change username. | R | `src/telegram/utils.py:367`, `src/users/models.py:50` | High | 1 |
| X-02 | Writes normal text such as "hello, I paid": no reply at all. | R | no fallback handler | High | 1 |
| X-03 | Taps a button whose message Telegram will not delete: nothing happens. Affects the "I joined" button and campaign buttons. | R (refusal simulated) | `src/telegram/user/user_handlers.py:252,361,413` | High | 1 |
| X-04 | The channel-membership check fails: the bot goes silent for everything. | R | `src/telegram/user/user_handlers.py:83` | High | 1 |
| X-05 | Banned or disabled customers can still use the bot. Policy question. | C | no check in `src/telegram` | Medium | 4 |

## 5. Phase 1 in detail: nobody pays or asks and hears nothing

In this order. Each item needs a test that fails before the fix.

**1. Late receipt (T-01, T-05)**
- Change: give the receipt step a longer limit than the amount step (24 hours **[owner]**). A photo or file that arrives with no open top-up gets a reply with a top-up button and the support contact.
- Accept when: a receipt sent at 20 minutes creates the pending payment; one sent after the limit gets a reply; a failed download gets a "send it again" reply and the step stays open.

**2. Paid but servers full (B-01)**
- Change: tell the admin once per order, and tell the customer once that the order is paid, is waiting for capacity, and will complete by itself.
- Accept when: ten job runs on a full plan send one admin alert and one customer message; freeing a place completes the order without a second charge.

**3. Web-panel decisions on bot top-ups (T-02, T-03)**
- Change: for payments created by the bot, the panel's paid and cancelled actions go through the existing `approve_topup` and `reject_topup`, and the customer is notified. Other payments keep today's path.
- Accept when: the same amount credits the same total from the bot and from the panel; cancelling sends one message; approving in both places still credits once.

**4. Username lock-out (X-01)**
- Change: identify customers only by Telegram chat ID. When a username is already on another row, clear it there, because Telegram allows one live holder, and give the current holder the name. A new customer whose name is taken gets a fallback internal `username`.
- Accept when: both a new and an existing customer with a clashing username can open profile, top-up and My Services; the other row keeps its balance and services; access never moves between rows.

**5. Menu trap (T-04, S-01)**
- Change: let menu buttons and commands work during a top-up (the amount step closes; the receipt step stays open, because the money may already be sent), reusing `purchase.MENU_CAPTIONS` as the discount step does. Starting a rename closes an open top-up step.
- Accept when: each menu button and `/help` works from both top-up steps; a rename reply is never read as an amount, even when it is digits.

**6. Reserve-aware notices (N-01)**
- Change: skip the "buy to renew" reminders when a paid reserve exists (`get_reserved_order`). At the end, say the reserve is starting instead of "disabled, buy".
- Accept when: a reserve holder gets no renew request at 3 days, 80%, 95% or the end; a customer without a reserve gets exactly today's messages.

**7. No silent taps or messages (X-02, X-03, X-04, B-02, S-02, T-06)**
- Change:
  - Add a last-in-line reply for unmatched private messages, with the menu and support. It must load after every other handler and ignore admin replies.
  - If an old message cannot be deleted, send the new one anyway.
  - If the membership check errors, tell the customer to try again and alert the admin. Do not let them skip the check.
  - Any purchase error answers the customer. It must not invite a second purchase when the first may have gone through.
  - A disabled service opens a short explanation with a renew button.
  - A top-up that cannot reach the payment bot alerts the main admin.
- Accept when: each case above produces one customer-visible answer.

**Known limits after phase 1**
- Tapping "enter discount code" while a receipt is awaited still closes the receipt step.
- The "servers full" admin alert is retried after a network failure, but not when Telegram itself rejects the message.
- The fallback reply has no per-customer rate limit.
- Approving an already rejected bot top-up in the panel still uses the old path, without the bonus.

## 6. Later phases

**Phase 2: buy and top up without starting over**
- B-03: show price, balance and the missing amount with a top-up button; after approval offer "continue purchase", with price and code checked again.
- B-04: deliver the link, end date, QR and guide buttons in the completion message.
- B-05, B-06: full plan details on confirmation; a real price list from the enabled services.
- T-07 to T-11: reject reason, request status and cancel, bonus hint, flexible amounts, limits (if the owner wants them enforced).
- N-02: a "renew this service" button on reminders, using the existing renew callback.

How phase 2 fits together:
- The low-balance screen's button is `tu:start:<service_id>:<account_id>`. Tapping it starts a top-up and remembers the plan (`src/topup/resume.py`, 7 days, no migration).
- Approval in the payment bot or the web panel adds `tu:buy:<service_id>:<account_id>`, which opens a fresh confirmation. Price, code and ownership are checked then, never taken from the button.
- Account details are shown after the amount, so a too-small amount is refused before the transfer.

Known limits of phase 2:
- The free test limit is checked before the order, so two taps on two old confirmations at almost the same moment can give a second free test service.
- A remembered plan stays for 7 days and is not cleared by a purchase. "Continue purchase" opens a fresh confirmation, so it never buys by itself.
- With a unit, decimals are refused: «1.5 میلیون» gets the invalid-amount message, not a guess.

**Phase 3: clearer services and self-service**
- S-03: the rename step is kept in the database like the other typed steps, so a restart does not lose it. Any typed text is taken, not only a reply. A name is one line of 1 to 40 characters.
- S-04: remaining days, remaining volume and device limit on the service screen, the time it was shown, and how often usage is updated. "Refresh" always answers.
- S-05: a "history" button in the profile: the last 10 balance changes, orders and payments of that customer.
- S-06: the QR tap is always answered, and the image is no longer written to disk (it holds the subscription link).
- S-07: points are shown with their toman value (`CLUB_SCORE_PRICE`).
- S-08: services made from the free test plan get the test prefix, so they get no renew offers or reminders. The free plan is not offered in the buy and renew lists (part of issue 87).
- B-07: one message for "charged" and "order paid", then the completion message.
- B-08: an empty renew list says why and offers a new service.
- N-03: a second reminder on the last day, also after an early discount message.
- N-04: nothing is removed without a warning at least one day earlier. A service with a paid reserve is never removed.

How phase 3 fits together:
- Two parts with no shared files: bot screens (S-03 to S-07, B-08) and jobs and money (S-08, B-07, N-03, N-04).
- No migration. The rename step uses `flow_state`; the last-day reminder uses the existing `one_day` level.

Known limits of phase 3:
- Free services made before this change keep their old name and normal treatment: changing it would break their server sync.
- With removal switched on, free services fall under the existing test rules: removed without a warning when they end, or when unused for `REMOVE_UNUSED_TEST_ACCOUNTS_LAST_DAYS` (default 1 day).
- A service extended by an admin after a reminder does not get that reminder again for the new end date, as before.
- The service screen shows how often usage is updated, not the exact time of the last update: that would need a new index on a large table.
- With removal switched on, a service is removed a day after its warning even when the warning could not be delivered, so a customer who blocked the bot does not keep it. A short Telegram error counts as a failed warning too.

**Phase 4: needs an owner decision first**
- S-09, S-10, S-11, T-12, X-05: see [the phase 4 design](2026-12-20-customer-journey-phase-4.md). B-09 is dropped by the owner.

## 7. Constraints

- Versions, migration and test rules from `CLAUDE.md`.
- Every phase touches money or Telegram handlers, so each gets the `backend-design:security-reviewer` pass before merge.
- Customer text stays Persian and follows the current tone.
- Each phase ships alone. Phase 1 is better as several small PRs, one per numbered item.

## 8. Measuring it

No baseline exists, so take one before phase 1 ships. Targets are **[call]**.

| Measure | Source | Target |
|---|---|---|
| Paid orders waiting over 10 minutes with no customer notice | orders, notifications | 0 |
| Bot top-ups approved with the wrong bonus | payments | 0 |
| Renew reminders sent to reserve holders | orders, notifications | 0 |
| Time from receipt to decision (median) | payments | Baseline first |
| Refused for low balance, then bought within 24 hours | needs a new log entry | Baseline first, then improve in phase 2 |

## 9. Owner decisions

**Decided for phase 1 [owner]**
1. A receipt stays acceptable for 24 hours.
2. When servers are full the order keeps waiting; no automatic refund.

**Decided for phase 2 [owner]**
3. No fixed review time: the bot says the request is in the queue and the result will be sent.
4. Only the minimum payment (`min_payment_amount`) is shown and enforced. Daily limits stay ignored.

**Decided for phase 4 [owner]**
5. No online payment.
6. Customers may replace their own subscription link, with no limit.
7. A banned customer cannot order, and all their services are disabled with a standard note. Removing the ban turns them back on; paid orders stay on hold meanwhile.
8. A reserve cannot be started early, only cancelled.

## 10. To check, not counted as findings

Before releasing phase 2:
- Look at "Min Amount per Payment" on every live payment account. The panel used to call this field "Min Daily Amount", so it may hold a daily figure, and the bot will now refuse anything below it.

In the final phase, live, with the owner's own account (moved here from phase 1 by the owner):
- A receipt sent 20 minutes after starting is recorded.
- Approving 200,000 in the web panel on an account with a 10% bonus credits 220,000 with one message; cancelling sends one message and changes no balance.
- Phase 2: low balance, top up, approval, "continue purchase", then the completion message with a working link, QR and guide button, and no link in the admin copy. Also cancel an open request, reject one with a typed reason, and tap "renew" on a reminder.
- Phase 3: rename a service by typing; open its details and tap "refresh" twice; get the QR; open the three history views; renew when every service has a reserve; buy a plan and count the messages (one for the charge, then the completion); get the last-day reminder.
- A new purchase on a full test zone sends one notice to the customer and one to the admin, then completes without a second charge once there is room. Use a temporary zone and service, never a real zone.

Other open points:

- Telegram's age limit for deleting messages (48 hours, from memory), which decides how often X-03 happens.
- Whether the help-page URLs are set in production. If empty, the help buttons would probably fail.
- Whether the server clock is UTC. `review_accounts` mixes UTC and local time, so another zone would shift expiry.
- [Issue 87](https://github.com/eloravpn/EloraVPNManager/issues/87) (receipts arriving without approve buttons, free test sold from the list) and [issue 83](https://github.com/eloravpn/EloraVPNManager/issues/83) (notices not sent): open reports, not reproduced here.
