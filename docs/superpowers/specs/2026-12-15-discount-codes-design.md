# Discount Codes (release 1)

**Status:** Approved by the owner 2026-12-15
**Size:** Project (full design)
**Approach:** 1, one offer with many codes (picked by the owner 2026-12-15)

Words used here: an **offer** is the discount and its rules. A **code** is the text a customer uses; it belongs to one offer. A **use** is one paid order that had a code.

---

## 1. Intent and why

The owner wants discount codes that bring in new customers and win back lost ones. Today the only discount is `Service.discount`, which every customer sees, so there is no way to make an offer to some people, for a limited time, or to see what it brought in.

**Success means:** the admin creates an offer, sends its code to a group in the bot or shares a link, the right customers pay less at checkout, and the admin can see what the offer earned and cost.

## 2. Scope

**What the owner asked for**
1. Time-limited codes.
2. Codes for specific services.
3. Rules on purchase amount, number of purchases and wallet balance.
4. Rules on registration date (tenure).
5. Required membership of a specific channel.
6. Delivery through bot messages.
7. First-purchase-only codes (A), code links (D), personal codes (E), results report (I).

**Not in this release**
- Automatic sending: win-back, test-to-paid, expiry reminders, early renewal. That is release 2 and gets its own design. It will issue personal codes from these offers.
- Welcome codes for invited friends, partner commission, extra days or data instead of money.
- Codes on orders created in the panel. Admins keep the manual discount field.
- Sending a code to one hand-picked customer. Workaround: a shared code with a total limit of 1.
- More than one code on an order.

**Anti-goals** (failure even if it technically works)
- A customer is charged more than the confirmation message showed.
- A limited code is used more times than its limit.
- Topping up makes the bot forget the customer's saved code.
- A personal code works for someone else.
- A code problem blocks a normal full-price purchase.

## 3. Constraints

- Python 3.9, FastAPI 0.95, Pydantic v1, SQLAlchemy 2.0. Panel: React 18, MUI 5, Formik + Yup, yarn. No new dependencies.
- One new Alembic revision on top of the current head. Never edit old ones.
- PostgreSQL in production, in-memory SQLite in tests with `tables=`.
- The bot sells only from wallet balance. `create_order` debits it in the same call, and `create_transaction` commits inside that call, so a use has to be written before `_process_order`.
- `src.telegram` imports `app`, so `src/commerce` and the new service must not import `src.telegram`.
- Bot text is Persian, panel text is English, amounts are whole Toman.
- Changes touch money and bot handlers: they need a `backend-design:security-reviewer` pass before merge.

## 4. Approaches considered

| | 1. One offer, many codes (picked) | 2. Every code stands alone | 3. Wallet credit |
|---|---|---|---|
| Personal codes | one offer, one code row per customer | a full copy of the rules per customer | no codes |
| Edit or pause | once | once per copy | not possible after crediting |
| Report | per offer | has to be stitched together | none |
| Cost | one more table | smallest | costs money even if nobody buys; can't expire or be limited to services |

## 5. Rules of an offer

**Discount:** either a percent (1-100) with an optional maximum amount, or a fixed amount.

`base = service.price - service.discount`
`percent: min(base * percent // 100, max_amount)`; `fixed: min(amount, base)`
`payable = base - code_discount` (never below 0)

**Conditions.** All are optional, and every one that is set must pass.

| Condition | Meaning |
|---|---|
| Starts / ends | Valid from the start and until the end moment. |
| Services | Either all services, including ones added later, or only the listed ones. |
| Order amount min / max | Compared with `base`. |
| Total spent min / max | Sum of what the customer paid for past purchases. |
| Purchases min / max | Number of past purchases. Max 0 is a first-purchase-only offer. |
| Balance min / max | Wallet balance just before paying. |
| Member for min / max days | Whole days since `User.created_at`. If that is missing, the rule fails. |
| Channel | The customer must be a member of this channel. |
| Works with service discounts | On by default. When off, the code is refused on a service that already has its own discount. |
| Total uses | Limit across all customers. Empty means no limit. |
| Uses per customer | Default 1. |

A **past purchase** is an order with status paid or completed that cost more than 0, or that used a code. The second part stops a 100% code from leaving someone a "first-time buyer". Free test orders never count.

The same definition fixes a gap in existing campaigns: the **Never bought** group currently leaves out people who only took the free test, because that test is stored as a completed order. They are the best audience for a first-purchase offer. `_has_purchase` in `src/campaign/segments.py` switches to the shared definition, which also affects **Lapsed buyers**.

**Free services:** a code can't be applied when `base` is 0. It stays saved.

**Both new and recharge orders** accept codes.

## 6. Codes

- 4-32 characters: `A-Z`, `0-9`, `_`, `-`. Stored in upper case and unique across all offers. Input is trimmed, upper-cased, and Persian or Arabic digits become Latin ones.
- **Shared offer:** has exactly one code. The admin types it or presses Generate.
- **Personal offer:** codes are created when a campaign is sent, one per recipient. Each has 8 random characters from `secrets` without look-alikes (`0 O 1 I L`), belongs to one customer, and works once. "Uses per customer" is hidden and fixed at 1 per code.
- **Valid for N days** (personal offers, optional): each code expires N days after it is created. The earlier of this and the offer's end date wins.
- A personal code used by anyone else gets the same answer as a code that doesn't exist.
- Shared or personal, and the text of a shared code, can't change after creation. Everything else can. Edits apply to later purchases only, because each use stores its own amounts.

## 7. Customer experience in the bot

### Getting a code in
1. **Typing it:** the confirmation message has a "کد تخفیف دارم" (I have a code) button. The bot asks for the code, and the reply returns to the same service's confirmation.
2. **Link:** `https://t.me/<bot>?start=c_<CODE>`. Invite links are a bare number, so the two can't be confused.
3. **Campaign button:** "Use discount code", with callback `dc:use:<CODE>`.

All three save the code for that customer. One code is saved at a time, and a new valid one replaces it. Invalid input never removes a saved code.

**Saving from a link must happen before the join-channel check**, in the same place referral links are read. Otherwise a new customer who has to join first loses the code. That filter can run more than once for one message, so saving must be repeatable without side effects. Once the customer is in, the welcome message (both from `/start` and from "I have subscribed") is followed by a short message with the saved offer and a Buy button. It is a separate message because one message can't carry both the main menu and a button under the text.

The top-up amount step currently reads all text, including `/start`, as an amount, so a code link tapped at that moment would be lost. It must let `/start` through, and so must the receipt step (which answers any text with "send a photo") and the new code-entry step.

A link with a code doesn't credit an inviter.

### What is checked when
- **On saving:** the code exists, belongs to this customer, isn't paused, ended or used up, and the customer passes the conditions that don't depend on a service. Balance and channel are *not* checked yet, since the customer can still fix those. An offer that hasn't started is refused, with its start date.
- **On showing the confirmation:** everything.
- **On paying:** everything again, with locks (section 8).

### Confirmation
With a valid saved code:

```
✴️ 3-month, 100 GB
Price:             500,000
Code NOWRUZ20:    -100,000
You pay:           400,000 Toman

[ ❌ Cancel ]  [ ✅ Confirm ]
[ Remove code ]
```

If the saved code doesn't work for this order, the full price is shown with the reason, and the customer can still buy at full price. Without a saved code the message is as it is today plus the "I have a code" button.

### Charged exactly what was shown
The confirm button carries the amount it showed: `buy_service_step_2:<service>:<account>:<payable>`. If the amount at payment is **higher**, nothing is charged, and the bot shows an updated confirmation with the reason. If it is equal or lower, the order goes through. Old buttons without the amount work as they do today, without a code.

### Not enough balance
The message gives the amount needed and says the code is saved and until when it is valid. The code is still there after the top-up.

**Decided by the owner:** saving a code doesn't reserve a use. While an admin reviews the receipt, the code can end, be paused, or run out. The message says the code is limited and when it ends.

### After paying
The saved code is cleared if it was used. A full-price purchase where it didn't apply keeps it. The "order registered" message shows the amount saved.

### Reasons for refusal
Each has its own Persian text: not found, paused, not started, ended, used up, already used by you, wrong service, order amount too low or high, first purchase only, other purchase-count rule, total-spent rule, balance rule (with the amount), membership-age rule, channel needed (with a join button), channel can't be checked now, not with discounted services, free service.

### Typing state
Use the existing `flow_state` row (`src/topup/flow.py`, role `customer`, a new step `ENTER_DISCOUNT_CODE`, payload service and account). Starting a top-up replaces it, and the 15-minute expiry applies. Clear it before setting it, because `set_step` merges old payload. Pressing a main-menu button while the bot waits for a code must open that menu, not be read as a code; `/cancel` and "انصراف" cancel. Handlers are matched in file-path order, first match wins.

## 8. Paying safely

`create_order` gets an optional code. Panel callers don't pass one and behave exactly as before. With a code, in one database transaction and before `_process_order`:

1. Lock the customer row, so two purchases by one customer run one after the other.
2. Add 1 to the offer's use counter in a single `UPDATE ... WHERE active AND (no limit OR used < limit)`. No row changed means paused or used up.
3. Check all conditions again with fresh data, including uses per customer.
4. Work out the discount, compare with the amount shown, and set `Order.total_discount_amount = service.discount + code_discount`.
5. Write the use and clear the saved code.
6. Continue with the normal balance check and debit.

Any refusal or error rolls everything back, counter included. Every refusal is an `EloraApplicationError`, so the existing double-tap guard (`place_paid_order_once`) frees the button for another try.

The **channel check** is a Telegram call, so the bot layer makes it before the transaction starts and passes the answer in. If Telegram can't answer, the code is refused for now with "try again"; buying at full price still works.

A fully discounted order (payable 0) goes through as paid with no transaction row, as free orders do today.

**Effects elsewhere:** the inviter's percent-per-order reward is based on what was actually paid, so it shrinks with the discount. The fixed invite rewards (inviter points and friend bonus) do not: any completed order that cost more than 0 unlocks them in full, and rewards set to pay on joining need no order at all.

**Decided by the owner:** a discounted first order still unlocks the full fixed rewards. The invite code doesn't change.

## 9. Data

New folder `src/discount/` with the usual `models.py`, `schemas.py`, `service.py`, `router.py`.

**`discount_offer`**: id, name, kind (`shared`/`personal`), discount_type (`percent`/`fixed`), discount_value, max_discount, every condition from section 5 as its own nullable column, channel, stacks_with_service_discount, max_uses, max_uses_per_user, valid_days, used_count (not null, default 0), active, created_by, created_at, modified_at.

**`discount_offer_service`**: offer_id, service_id. `discount_offer.all_services` (bool) says whether the list applies, so an offer whose last listed service is deleted matches nothing instead of everything. Deleting a service removes its rows.

**`discount_code`**: id, offer_id, code (unique), user_id (null for shared), campaign_id (nullable), expires_at (nullable), created_at.

**`discount_use`**: id, offer_id, code_id, user_id, order_id (unique), gross (service price), service_discount, code_discount, paid, first_purchase (bool), created_at. Amounts are copies, so later edits don't change the report.

**`discount_saved_code`**: user_id (primary key), code_id, created_at.

**`campaign.discount_offer_id`**: nullable, existing rows stay null.

**Deleting things**
- An order: the use stays, with `order_id` null, and still counts towards limits.
- A customer: their saved code goes; uses and personal codes stay with `user_id` null so totals remain right. A personal offer's code without a customer works for nobody.
- An offer: allowed only if it has no uses and was never sent in a campaign. Otherwise, pause it.

Times are stored in UTC like the rest of the database. The panel converts from the admin's local time.

## 10. Admin panel

Any logged-in admin has access, the same as campaigns.

### Discount Codes page (new menu item next to Campaigns)

```
Discount Codes                                   [ + New offer ]
Name           Code         Discount      Uses      Sales     Cost     Status
Nowruz         NOWRUZ20     20%, max 100k  37/100   14.8M     3.7M     Active
Come back      Personal     50,000         12/400    4.1M     600k     Ends in 3 days
```

Status is worked out: Scheduled, Active, Ended, Used up, Paused. Row actions: Results, Edit, Copy code link (shared only), Pause/Resume, Duplicate, Delete.

### Offer form
Sections: **Discount**, **When**, **Which services**, **Who can use it**, **Limits**. "Who can use it" starts with a "First purchase only" switch, which sets maximum purchases to 0. A one-line plain summary at the bottom reads the offer back: "20% off (up to 100,000) on 2 services, first purchase only, until 20 Dec, 100 uses".

The panel warns, without blocking, when a fixed amount covers the full price of a selected service.

**Channel field:** takes `@name` or a `t.me/name` link, public channels only. On saving, the server asks Telegram whether the bot is an admin there, and refuses with a clear message if not. The main channel (`TELEGRAM_CHANNEL`) is already required of customers by default, so the help text says this field is for other channels.

### Results
Top: uses, customers, first-time buyers, list price total, discount given by the code, amount received. For personal offers also: codes sent, and percent used. Below: a paged list of uses with date, customer, order, service, code, discount and paid amount. All-time only, no date filter.

### Campaigns
The New campaign page gets an optional **Discount offer** picker listing active and scheduled offers.
- The message must contain `{discount_code}`, filled with the shared code or the recipient's own.
- The button builder gets a "Use discount code" action, available only with an offer selected. It is stored with a placeholder and filled in per recipient.
- Personal codes are created in the same transaction as the campaign's messages. Length checks use the longest possible code.
- A test send uses the shared code, or `SAMPLE-CODE` for personal offers, and creates no code.
- An admin warning, not a block, appears if the offer isn't active yet or the chosen group is larger than the uses left.
- Sending the same personal offer in two campaigns gives each customer a new single-use code each time.
- The check that blocks an identical campaign sent twice also compares the offer.
- Duplicating a campaign keeps the offer if it can still be used.
- Canceling a campaign leaves unsent codes unused; nobody has received them. "Codes sent" counts only messages with status sent.

## 11. API

Under `/api/discounts`: list, create, get, update, delete, pause/resume, uses (paged) and results. All use `Admin.get_current`. Update requests that try to change kind or code text are refused with 400; duplicate code text gives 409. Inputs are bounded on the server: percent 1-100, amounts and counts not negative, max not below min, end after start.

## 12. Testing

Backend, in the repo's SQLite style:
- Discount maths: rounding, cap, fixed amount over price, zero price.
- Each condition at its edges, and the past-purchase definition (test order, 100% code).
- Limits: total and per customer, refused at payment after being fine at confirmation, counter restored after a failed payment.
- Higher-than-shown price is never charged.
- Orders without a code behave exactly as before.
- Someone else's personal code looks nonexistent.
- Link saved before joining the channel; not cleared by a top-up; cleared after paying.
- Campaign personal codes: one per recipient, none on a test send, all rolled back if creation fails.
- Deleting an order, customer and service.

Locking can't be proven on SQLite. Check it once by hand against PostgreSQL with two purchases at the same moment for the last use.

Panel: offer form rules, summary line, keyboard builder round trip for the new action.

## 13. Left to the builder

File and function names, exact Persian wording (the owner reviews it in the bot), index choices, panel component structure, and how to split the work. Suggested order: offers and maths, payment, bot, panel page, campaigns, results.
