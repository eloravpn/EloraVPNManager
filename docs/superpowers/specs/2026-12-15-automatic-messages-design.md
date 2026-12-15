# Automatic discount messages (release 2): design

Date: 2026-12-15. Status: waiting for the owner's approval.
Builds on `2026-12-15-discount-codes-design.md` (release 1, merged in PR 119).

Marks: **[owner]** = decided or accepted by the owner. **[call]** = my choice, open to correction.

## 1. Intent and why

In release 1 the admin sends codes by hand, one campaign at a time. Release 2 makes the bot send the right customer a personal code at the right moment, to keep customers who are about to leave, turn free tests into purchases, and bring back customers who left. The reason is my reading of the request; the owner has not corrected it.

**Success means:** the admin sets up a message once, it keeps running safely, and the admin can see what it sold and what it cost.

## 2. Scope

**In:** three ready-made messages **[owner]**:

| Kind | Who | When |
|---|---|---|
| `renew_early` | Service ending soon, not yet renewed | 3 days before the end |
| `test_to_paid` | Took the free test, never bought | 1 day after the test ends |
| `win_back` | Bought before, no active service | 30 days after the last service ended |

**Out**
- Other triggers, a rule builder, and repeating campaigns.
- Photos, and more than one offer or message per kind.
- A trigger for services whose *data* is running out. The existing 80% and 95% notices stay as they are.
- Tying a code to one service account. A renewal code can also buy a new service **[call]**: it is still a sale.
- Changing the "expired recently" campaign audience.

**Anti-goals**
- A customer gets the same occasion's message or code twice.
- Someone who has already renewed gets a discount for renewing.
- Switching a message on messages every old customer at once.
- A customer loses today's plain expiry reminder because of this feature.

## 3. Constraints

- Versions and test rules from `CLAUDE.md`. New Alembic revision; existing ones unchanged. Security review before merge.
- **Accounts can be deleted** (`ENABLE_REMOVE_DISABLED_ACCOUNTS`), so free tests and past purchases are read from orders. Orders are kept.
- **Notifications linked to an account are deleted on renewal and on account deletion**, so they can't record what was sent. These messages get their own log, and their notifications carry no `account_id`.
- **A renewal bought early stays a `paid` order** until the running service ends. That is how "already renewed" is recognised.

## 4. Approaches

1. **Three ready-made messages. Picked by the owner.** Simple and hard to misuse. A fourth kind needs code.
2. Repeating campaigns: reuses a known page, but every audience must be set up correctly, and "3 days before the end" fits poorly.
3. Rule builder: most flexible, most work, easiest to get wrong with real money.

## 5. Who gets each message

All three need a customer who is enabled, not banned and has a Telegram chat, the same as campaigns. "Past purchase" and "active account" are the existing shared definitions (`past_purchase`, `active_account_condition`).

### `renew_early`
- An active, non-test account with `now < expired_at <= now + days`.
- It has no order with status `paid`.
- It hasn't had the plain expiry reminder in the last 14 days. (Renewal deletes the old reminder, but a manual extension doesn't, so "ever" would block extended services.)
- "Now" is the same clock the plain reminder uses (server local time, as `expired_at` is written). With UTC here, the plain reminder could go out first on a server that isn't set to UTC.
- It hasn't had this message for this end date, nor in the last 7 days. The second part stops a small manual extension from producing another code **[call]**.

A customer with two services ending gets one message per service.

### `test_to_paid`
- Has an order for `TEST_SERVICE_ID`, no past purchase, no active account.
- The latest test's end (`created_at + duration` days) is at least `days` ago and at most 30 days ago. Older tests are left to campaigns **[call]**.
- **Once ever per customer**, because the free test can be taken again every few days.

If no free test service is set (`TEST_SERVICE_ID` is 0), the card says so and can't be switched on.

### `win_back`
- Has a past purchase, no active account, and no order with status `paid`.
- The last service ended at least `days` ago. Last end = the latest of `created_at + duration` over past purchases and `expired_at` of any account they still have.
- At least `repeat_days` (default 90) since their last win-back message.
- At most 3 win-back messages since their last purchase, then it stops **[call]**.
- A service that stopped early because its data ran out counts from its planned end date **[call]**. The data notices already cover the moment it stops.
- Most recently ended first, since they are the likeliest to return.

The three groups don't overlap for one service: renewing needs an active account, and the other two need none; one needs no purchase, the other needs one.

### The offer's own rules
Before issuing a code, run the release 1 customer check (`check_customer`) for that offer. A customer it would refuse is skipped, gets no code, and doesn't count toward the daily limit. Balance, channel and service rules are not checked here, because the customer can still meet them.

## 6. Sending

**Settings per kind**

| Setting | renew_early | test_to_paid | win_back |
|---|---|---|---|
| On | off | off | off |
| Days | 3 (3-14) | 1 (0-14) | 30 (7-365) |
| Repeat after days | - | - | 90 (30-365) |
| Daily limit | 100 (1-1000) | 100 (1-1000) | 100 (1-1000) |
| Offer | a personal offer | a personal offer | a personal offer |
| Message | section 7 | section 7 | section 7 |

- **Daily limit** = messages of that kind created in the last 24 hours.
- A kind sends only when it is on and its offer is **active** now. If the offer is scheduled, paused, ended or used up, nothing is sent, and the card says why. Sending resumes by itself when the offer is active again.
- `test_to_paid` and `win_back` run hourly from 10:00 to 21:59 Tehran time, so nobody gets a promotion at night **[call]**.
- `renew_early` runs inside the existing expiry reminder job, just before the plain reminder, at that job's times.

**Plain expiry reminder.** It skips a service that got `renew_early` for this term. Every other service gets it exactly as today: when the message is off, the offer is unusable, the daily limit is reached, or the offer's rules exclude the customer. The smallest allowed value of 3 days keeps `renew_early` ahead of it. It still goes to people who already renewed, as today; changing that is not part of this work **[call]**.

**For each customer, in one transaction:** write the log row, issue the code, create the notification, commit. The log has a unique key on (kind, customer, occasion), so a job that runs twice can't send twice: the second insert fails, and that customer is rolled back and skipped. An error for one customer is logged and doesn't stop the others.

Delivery then uses the existing queue, including its Telegram rate-limit handling. A failed delivery is not retried. Admins don't get a copy of each message.

Switching a kind off stops new messages. Ones already queued (usually under two minutes' worth) still go out.

## 7. What the customer sees

Placeholders: `{first_name}` and `{discount_code}` in all; `{service_name}` and `{days_left}` in `renew_early` only. `{discount_code}` is required. Any other use of a listed placeholder is refused when saving. All inserted names are HTML-escaped, and a customer's own text is filled in last so it is never searched for placeholders. Length limits follow campaigns.

Default texts, editable by the admin:

**renew_early**
```
سلام {first_name}
کمتر از {days_left} روز تا پایان سرویس {service_name} شما باقی مانده است.
اگر همین حالا تمدید کنید، با کد زیر تخفیف می‌گیرید:
<code>{discount_code}</code>
بسته جدید بعد از پایان سرویس فعلی شروع می‌شود و هیچ روزی از دست نمی‌رود.
```
**test_to_paid**
```
سلام {first_name}
امیدواریم از سرویس رایگان راضی بوده باشید.
برای اولین خریدتان این کد تخفیف را هدیه بگیرید:
<code>{discount_code}</code>
```
**win_back**
```
سلام {first_name}
مدتی است که سرویس فعالی ندارید و جای شما خالی است.
این کد تخفیف فقط برای شماست:
<code>{discount_code}</code>
```

`{days_left}` is rounded up, so "less than N days" is always true.

**Button, fixed.** `test_to_paid` and `win_back` use the release 1 "use code" button (`dc:use:<CODE>`). `renew_early` gets `dc:renew:<account>:<CODE>`: it saves the code in the same way, then answers with a button that opens renewal for **that** service (`recharge_service_1:<account>`). If the code is refused, the reason is shown with the same renew button. If the service is gone or isn't theirs, it behaves like `dc:use`.

From there, price, rules, locking and payment are release 1, unchanged.

## 8. Data

New folder `src/auto_message/` with the usual files, plus its job in `src/jobs/`.

**`auto_message`** (settings): kind (primary key), enabled, offer_id (nullable, references `discount_offer`), days, repeat_days (nullable), daily_limit, message, modified_by, modified_at. The migration adds the three rows, switched off.

**`auto_message_send`** (log): id, kind, user_id (set to null when the customer is deleted), occasion, code_id, notification_id (set to null when the notification is deleted), created_at. Unique on (kind, user_id, occasion). Indexed for the 24-hour count.

Occasion: `renew_early` = account id and end date; `test_to_paid` = a fixed word; `win_back` = last purchase's order id and the message number (1-3).

**Changes to release 1**
- `issue_codes`: the campaign becomes optional.
- "Codes sent" and "% used" on the offer's results page also count codes sent by automatic messages.
- An offer chosen for a kind, or already sent by one, can't be deleted; the refusal says so. Pause it instead.

## 9. Admin panel

New page **Automatic Messages**, next to Discount Codes in the menu. English, left to right, and usable on a phone. Any logged-in admin has access, the same as campaigns.

```
Automatic Messages

Renew early                                              [ On  o]
Sent 3 days before a service ends, unless it is already renewed.
Offer: Renewal 10%      Daily limit: 100      12 match now
Last 30 days:  84 sent   31 used (37%)   12.4M sales   1.4M cost
                                                          [ Edit ]

Test to paid                                             [o  Off]
Sent 1 day after a free test ends, if they never bought.
! Choose an offer to switch this on.                      [ Edit ]
```

- **Edit** opens the settings, a message preview, and "Send test to me", which works as it does for campaigns.
- **Switching on** asks for confirmation with the numbers: "312 customers match now. Up to 100 are sent per day." The count doesn't apply the offer's own rules, and the dialog says so if the offer has any.
- If the offer gives codes no end (neither "valid for N days" nor an end date), the card suggests adding one. It doesn't block.
- If the notification jobs are switched off on the server, the card says messages won't be sent.
- **Results**: last 30 days and all time. Sent = delivered, used = codes used, sales = what customers paid, cost = what the code took off.

**What the results can't show:** some people would have renewed without a discount. The page says so in one line next to the `renew_early` results. A small discount is the safer start there.

## 10. Tests that must exist

- Each audience at its edges: exactly on the day, one day off, already renewed, only a free test, account deleted, two services, banned customer.
- The same job run twice, and two runs at the same time on PostgreSQL: one message, one code.
- After a renewal deletes notifications, the next term sends again and the old term doesn't; results keep the earlier sends.
- The plain reminder in each case in section 6: skipped once, otherwise sent.
- Daily limit over several runs; win-back stops at 3 and starts again after a new purchase.
- Offer paused or used up in the middle of a run.
- A customer named `{discount_code}` or `<b>` changes nothing.
- `dc:renew` with another customer's account or code.
- Migration up, down and up on PostgreSQL.

## 11. Left to the builder

Query shape, helper names, endpoint paths, component split and panel wording within the sketch. Reuse the campaign form's message editor, preview and offer picker.

## 12. Going live

Release 1 must be live first. All three start off, so the update itself sends nothing. Suggested order: `renew_early` with a small discount, then `win_back` with a low daily limit, then `test_to_paid`.
