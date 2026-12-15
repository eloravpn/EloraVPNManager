# Discount Codes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Admins create discount offers with rules, customers use their codes in the Telegram bot, campaigns deliver them, and the panel shows what each offer earned and cost.

**Architecture:** New feature folder `src/discount/`. `rules.py` works out amounts and checks conditions, `service.py` stores offers, codes, saved codes, uses and reports. `create_order` claims a code inside its existing transaction. The bot passes in the one thing only Telegram knows (channel membership). Campaigns fill `{discount_code}` per recipient.

**Tech Stack:** Python 3.9, FastAPI 0.95, Pydantic v1, SQLAlchemy 2.0, Alembic, pyTelegramBotAPI; React 18, MUI 5, Formik + Yup, dayjs.

**Spec:** `docs/superpowers/specs/2026-12-15-discount-codes-design.md`. Read it first. Where this plan is silent, the spec decides.

## Global Constraints

- Python 3.9 and Pydantic v1 only: no `match`, no runtime `X | Y`, use `.dict()`, `class Config`, `orm_mode`. No new dependencies, backend or panel.
- Run Python with `C:/Users/Nader/Desktop/Elora/EloraVPNManager/.venv/Scripts/python.exe` (called `$PY` below) from the worktree root. Baseline: 345 tests pass.
- `black` only on files you create. 24 existing files are not black-formatted: never reformat a whole existing file.
- Never edit `.env` files or committed Alembic revisions. Never run `alembic upgrade` without `--sql`; the reviewer runs real migrations on a scratch database.
- `src/discount/` (except `router.py`) and `src/commerce/` must not import `src.telegram`. `src/discount/` must not import `src.commerce.service` (it imports you).
- Amounts are whole Toman integers. Database times are naive UTC. Bot text is Persian, panel text is English.
- Every refusal is an `EloraApplicationError`, so `place_paid_order_once` frees the button.
- Orders created without a code and without `max_payable` must behave exactly as today.
- Tests: `unittest`, in-memory SQLite, always `create_all(..., tables=...)`. Write the test first and see it fail.
- Commit after each task. End messages with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Do not push or open a PR.

## Review Focus

Likely real-life cases the spec implies; each has a test in the task named.

1. The customer has 450,000, the price is 500,000, the code takes off 100,000: the purchase succeeds (Task 3).
2. The saved code stops working between confirmation and payment: nothing is charged, a new confirmation shows why (Tasks 3 and 4).
3. A new customer opens a code link before joining the channel, joins, and still has the code (Task 4).
4. A code containing `_` is shown in a bot message without breaking Telegram formatting (Task 4).
5. Production enforces foreign keys: deleting a customer, order or service that touches discount data still works (Task 1).

## File map

| File | Holds |
|---|---|
| `src/discount/models.py`, `schemas.py`, `exc.py` | tables; API shapes and enums; refusals |
| `src/discount/rules.py` | amounts, past purchases, conditions |
| `src/discount/service.py` | offers, codes, saved codes, claiming, results |
| `src/discount/router.py` | `/api/discounts` |
| `src/telegram/user/purchase.py` | confirmation, saving and channel-check helpers; **no handlers** |
| `src/telegram/user/discount_handlers.py` | bot handlers for codes |
| `src/telegram/user/discount_messages.py` | Persian texts, one per refusal reason |
| `panel/src/pages/discounts/**`, `panel/src/services/discountService.js` | panel |

**Handler loading gotcha:** `src/telegram/__init__.py` executes every `.py` file under `src/telegram` in sorted path order as a separate module copy. A module that has handlers must never be imported by another, or its handlers register twice. That is why helpers live in `purchase.py`.

---

# Stage A: offers and maths

### Task 1: Tables and migration

**Files:** Create `src/discount/__init__.py`, `models.py`, `schemas.py` (enums only for now), `src/migration/alembic/versions/<rev>_add_discount_codes.py`, `tests/discount_db.py`, `tests/test_discount_models.py`. Modify `src/campaign/models.py`, `tests/campaign_db.py`.

**Produces:** `DiscountOffer`, `DiscountOfferService`, `DiscountCode`, `DiscountUse`, `DiscountSavedCode`; enums `OfferKind(shared, personal)`, `DiscountType(percent, fixed)`; `tests.discount_db.make_engine()`.

Columns follow spec section 9. Exact names on `discount_offer`: `name` String(128), `kind`, `discount_type`, `discount_value` BigInteger, `max_discount`, `starts_at`, `ends_at`, `all_services` Boolean not null, `min_order_amount`, `max_order_amount`, `min_total_spent`, `max_total_spent`, `min_purchases`, `max_purchases`, `min_balance`, `max_balance`, `min_member_days`, `max_member_days`, `channel` String(64), `stacks_with_service_discount` Boolean not null default true, `max_uses`, `max_uses_per_user` Integer not null default 1, `valid_days`, `used_count` Integer not null default 0 server_default "0", `active` Boolean not null default true, `created_by` String(128), `created_at`, `modified_at`. Money columns are BigInteger. Conditions are nullable.

Foreign keys carry the deletion rules, so `remove_user`, `remove_order` and `remove_service` need no change:

| Column | ondelete |
|---|---|
| `discount_offer_service.offer_id`, `.service_id` (composite primary key) | CASCADE |
| `discount_code.offer_id` | CASCADE |
| `discount_code.user_id`, `.campaign_id` | SET NULL |
| `discount_use.offer_id`, `.code_id` | none (blocks deletion) |
| `discount_use.user_id`, `.order_id` (unique) | SET NULL |
| `discount_saved_code.user_id` (primary key), `.code_id` | CASCADE |
| `campaign.discount_offer_id` | none (blocks deletion) |

Indexes: every foreign key not already covered by a primary key or unique constraint. Add no ORM relationships to `User`, `Order` or `Service`: an ORM relationship would make SQLAlchemy run its own updates on delete.

- [ ] **Step 1: Write failing tests** in `tests/test_discount_models.py`. Enable `PRAGMA foreign_keys=ON` on the connection (the pragma is ignored inside a transaction). Through `user_service.remove_user`, `commerce_service.remove_order`, `commerce_service.remove_service` assert:
  - `test_deleting_an_order_keeps_the_use`: row stays, `order_id is None`
  - `test_deleting_a_customer_keeps_totals`: saved code gone; use and personal code stay with `user_id is None`
  - `test_deleting_a_service_keeps_the_offer_limited`: link row gone, `offer.all_services is False`
  - `test_code_text_is_unique`: second insert raises `IntegrityError`
- [ ] **Step 2:** Run `$PY -m unittest tests.test_discount_models -v`. Expected: import error.
- [ ] **Step 3:** Write the models. `src/campaign/models.py` gets `discount_offer_id` and imports `src.discount.models` so the key resolves in tests. `tests/campaign_db.py` adds the five tables to its list. `tests/discount_db.make_engine()` builds on `tests.campaign_db.make_engine(extra_tables=...)` with Transaction, Payment, PaymentAccount, FlowState, Referral and whatever the removal functions touch.
- [ ] **Step 4:** Hand-write the migration: `down_revision = "9d41c7a2e5b8"`, `upgrade` creates offer, offer_service, code, use, saved_code and adds `campaign.discount_offer_id`; `downgrade` reverses it and drops the two new PostgreSQL enum types. Check with `$PY -m alembic upgrade 9d41c7a2e5b8:head --sql` using `SQLALCHEMY_DATABASE_URL=postgresql://x:x@localhost/x` set for that one command, and compare every column with the models.
- [ ] **Step 5:** Run the full suite, then commit `feat(discount): tables for discount offers and codes`.

### Task 2: Amounts, conditions, offers and codes

**Files:** Create `src/discount/rules.py`, `exc.py`, `service.py`, `tests/test_discount_rules.py`, `tests/test_discount_service.py`. Modify `schemas.py`, `src/campaign/segments.py`, `tests/test_campaign_segments.py`.

**Produces:**

```python
# exc.py
class DiscountRefused(EloraApplicationError):
    def __init__(self, reason: DiscountReason, offer: Optional[DiscountOffer] = None): ...
class DiscountCodeTaken(EloraApplicationError): ...   # router answers 409
class DiscountChangeNotAllowed(EloraApplicationError): ...  # router answers 400

# rules.py
@dataclass(frozen=True)
class Quote:
    gross: int
    service_discount: int
    code_discount: int
    payable: int
def code_discount(offer: DiscountOffer, base: int) -> int
def past_purchase() -> ColumnElement            # boolean over Order
def purchase_stats(db, user_id) -> Tuple[int, int]   # (count, total spent)
def check_customer(db, offer, code, user, now) -> None       # raises DiscountRefused
def check_order(db, offer, code, user, service, channel_ok: Optional[bool], now) -> Quote

# service.py
def find_code(db, text: str, user_id: int) -> Tuple[DiscountCode, DiscountOffer]
def save_code(db, user: User, text: str) -> Tuple[DiscountCode, DiscountOffer]
def saved_code(db, user_id: int) -> Optional[Tuple[DiscountCode, DiscountOffer]]
def remove_saved_code(db, user_id: int) -> None
def create_offer(db, data: OfferCreate, admin_username: str) -> DiscountOffer
def update_offer(db, offer, data: OfferUpdate) -> DiscountOffer
def set_active(db, offer, active: bool) -> DiscountOffer
def delete_offer(db, offer) -> None
def issue_codes(db, offer, user_ids: List[int], campaign_id: int) -> Dict[int, str]  # flushes, never commits
def offer_status(offer, now) -> OfferStatus     # paused > ended > used_up > scheduled > active
```

`DiscountReason` (str enum): `not_found, paused, not_started, ended, used_up, already_used, wrong_service, order_too_low, order_too_high, first_purchase_only, purchase_count, total_spent, balance, member_days, channel_required, channel_unknown, not_with_service_discount, free_service`.

Decisions:
- `check_customer` covers: ownership, paused, not started, ended (offer and code expiry), total uses, uses per customer, purchases, total spent, member days. `check_order` runs it, then service, free service, service-discount rule, order amount, balance, channel. Saving uses only `check_customer`.
- Ownership failure and a personal code with no customer are `not_found`, never a reason that reveals the code exists.
- `max_purchases == 0` gives `first_purchase_only`; any other count failure gives `purchase_count`.
- Personal codes allow one use per **code**; shared codes allow `max_uses_per_user` per customer and offer.
- `channel_ok`: True passes, False is `channel_required`, None is `channel_unknown`. Ignored when the offer has no channel.
- End and expiry moments are exclusive: `now >= ends_at` is ended. Treat null `User.balance`, `Order.total`, `total_discount_amount`, `Service.discount` as 0.
- `normalize_code(text) -> str` in `schemas.py`: strip, translate Persian and Arabic digits (reuse the table in `src/topup/bonus.py`; make its name public), upper-case. `CODE_PATTERN = r"[A-Z0-9_-]{4,32}"`, use `fullmatch`.
- Personal alphabet: `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, length 8, `secrets.choice`. `issue_codes` regenerates any text that already exists.
- `save_code` replaces the previous saved code only after all checks pass. Two messages arriving together must not raise: catch `IntegrityError`, roll back, update the row.
- `OfferCreate` bounds: spec section 11. `fixed` requires a value ≥ 1 and no `max_discount`; `shared` requires `code` and no `valid_days`; `personal` forbids `code` and forces `max_uses_per_user = 1`; `all_services = false` needs at least one service. Datetimes with a zone are converted to naive UTC. `channel` accepts `name`, `@name`, `t.me/name`, `https://t.me/name` and stores the bare name matching `[A-Za-z][A-Za-z0-9_]{4,31}`; private `t.me/+...` links are refused.
- `update_offer` takes the same body; a different `kind` or code text raises `DiscountChangeNotAllowed`. `used_count` is never accepted from input.
- `delete_offer` raises `DiscountChangeNotAllowed` if there is a use or a campaign with this offer, also when only the database notices (`IntegrityError`).
- `src/campaign/segments.py` `_has_purchase` uses `past_purchase()`. Update the segment tests on purpose: a user with only a free test order **is** in "Never bought".

- [ ] **Step 1: Rules tests first.** With `base = 500_000`:

```python
self.assertEqual(code_discount(percent(20), 500_000), 100_000)
self.assertEqual(code_discount(percent(20, cap=50_000), 500_000), 50_000)
self.assertEqual(code_discount(percent(33), 100), 33)
self.assertEqual(code_discount(percent(15), 99), 14)          # floor
self.assertEqual(code_discount(percent(100), 500_000), 500_000)
self.assertEqual(code_discount(fixed(600_000), 500_000), 500_000)
self.assertEqual(code_discount(fixed(50_000), 0), 0)
```

  Then one test per `DiscountReason` asserting `error.reason`, testing min and max at the exact boundary (passes) and one past it (refused). Past purchases: free test order doesn't count; order of 0 with a use counts; `open`, `pending`, `canceled` don't count.
- [ ] **Step 2: Service tests.** Code `" nowruz۲۰ "` finds `NOWRUZ20`; a stranger's personal code is `not_found`; a refused code leaves the earlier saved one; `issue_codes` gives each user a different code and doesn't commit; each forbidden update and delete; `offer_status` for all five states.
- [ ] **Step 3:** Run both, see them fail. Implement. Run the full suite.
- [ ] **Step 4:** Commit `feat(discount): offer rules, codes and saved codes`. Say in the message that "Never bought" and "Lapsed buyers" now ignore free test orders.

**STOP. Report Stage A for review.**

---

# Stage B: payment

### Task 3: Pay with a code

**Files:** Modify `src/commerce/service.py` (`create_order` only), `src/commerce/exc.py`, `src/discount/service.py`. Test: `tests/test_discount_payment.py`.

**Consumes:** `check_order`, `Quote`. **Produces:**

```python
def create_order(db, db_user, order, db_account=None, db_service=None,
                 discount_code_id: Optional[int] = None,
                 channel_ok: Optional[bool] = None,
                 max_payable: Optional[int] = None)
class PriceChangedError(EloraApplicationError):   # .payable
# discount/service.py
def claim(db, user, service, code_id, channel_ok) -> Claim   # Claim(offer, code, quote, first_purchase); flushes, never commits
def record_use(db, claim, user, order) -> None               # writes the use, deletes the saved code; flushes only
```

Order inside **one** `try` whose `except` rolls back and re-raises:
1. If there is a `discount_code_id`: lock the customer row with `with_for_update(key_share=True)` and `populate_existing()`. The `key_share` form doesn't block campaigns that are inserting rows for this customer.
2. Reload offer and code with `populate_existing()`, run `check_order`, then claim with one `UPDATE discount_offer SET used_count = used_count + 1 WHERE id AND active AND (max_uses IS NULL OR used_count < max_uses)`. `rowcount != 1` raises `DiscountRefused(used_up)`. The UPDATE decides; the earlier check only gives the better reason.
3. Build the order with `total_discount_amount = service.discount + extra_discount + code_discount`.
4. If `max_payable is not None` and the payable is higher: `PriceChangedError`. This also applies with no code.
5. `_validate_order` (now inside the `try`), `db.add`, `flush`, `record_use`, then `_process_order`, which commits.

Update exactly one row in step 2 even when the ORM object is loaded: use `synchronize_session=False`. Don't set `used_count` in Python anywhere.

- [ ] **Step 1: Failing tests**, each asserting balance, `used_count`, use rows and saved code:
  - `test_balance_between_both_prices_is_enough`: balance 450_000, price 500_000, 20% off → paid 400_000, balance 50_000, one use with `gross=500_000, service_discount=0, code_discount=100_000, paid=400_000, first_purchase=True`, saved code gone
  - `test_service_discount_comes_off_first`: price 500_000, service discount 100_000, 10% → paid 360_000
  - `test_not_enough_balance_restores_everything`: counter 0, no use, saved code kept, no order
  - `test_higher_price_than_shown_is_refused`, with and without a code
  - `test_lower_price_than_shown_is_accepted`
  - `test_code_ended_after_confirmation_is_refused`
  - `test_last_use_goes_to_one_customer` (`max_uses=1`, second customer gets `used_up`)
  - `test_second_use_by_same_customer_is_refused`
  - `test_fully_discounted_order`: balance 0, 100% → paid order, no transaction row, one use, and the next first-purchase check refuses
  - `test_error_during_debit_restores_the_counter`: patch `_process_order` to raise
  - `test_order_without_code_is_unchanged`: same totals, transactions and notifications as before, and no `discount_*` query runs
- [ ] **Step 2:** See them fail, implement, run `tests.test_money_races`, `tests.test_order_account_owner`, then the full suite.
- [ ] **Step 3:** Commit `feat(discount): charge orders with a discount code`.

**STOP. Report Stage B for review.** The reviewer tests the two races on PostgreSQL.

---

# Stage C: bot

### Task 4: Codes in the bot

**Files:** Create `src/telegram/user/purchase.py`, `discount_handlers.py`, `discount_messages.py`, `tests/test_discount_bot.py`. Modify `src/telegram/utils.py`, `user_handlers.py`, `keyboard.py`, `messages.py`, `src/telegram/topup/handlers.py`.

**Produces:**

```python
# utils.py: new arguments are keyword with default None; with both None behavior is as today
def place_paid_order_once(chat_id, message_id, account_id, service_id, shown: Optional[int] = None)
def place_paid_order(chat_id, account_id, service_id, shown: Optional[int] = None)
def check_channel(channel: str, chat_id: int) -> Optional[bool]   # None when Telegram can't answer
# purchase.py
def code_from_start(text: Optional[str]) -> Optional[str]         # "/start c_X" -> "X"
def save_code_for(chat_id: int, text: str) -> str                 # HTML text: what was saved, or why not
def saved_offer_text(chat_id: int) -> Optional[str]
def confirmation(chat_id, service, account_id, note: str = "") -> Tuple[str, InlineKeyboardMarkup]
```

Decisions:
- `place_paid_order` with `shown=None` (old buttons, free test) ignores codes. Otherwise it reads the saved code, asks `check_channel` **before** any lock if the offer has a channel, and calls `create_order(..., max_payable=shown)`. On `DiscountRefused` it tries once more without the code, still with `max_payable=shown`: a full-price confirmation goes through, a discounted one raises `PriceChangedError`.
- On `PriceChangedError`, `buy_service_step_2` shows `confirmation(...)` again with a note that the price changed. The new confirmation itself carries the reason. Existing error handlers stay.
- `check_channel`: member, administrator, creator, or `restricted` with `is_member` is True. Any exception is None.
- Confirm button: `buy_service_step_2:<service>:<account>:<payable>`. Parse a missing or non-numeric amount as None.
- Other buttons: `dc:enter:<service>:<account>`, `dc:remove:<service>:<account>`, `dc:use:<CODE>`. Button data can be forged: check the service exists and is enabled, ignore bad numbers. `create_order` already refuses someone else's account.
- The "I have a code" button is hidden when the service costs 0. `buy_service_step_1` must not crash on an unknown service.
- `IsSubscribedUser.check` saves the link's code after `add_or_get_user` and before the membership check. It sends nothing. An error while saving is logged and must not stop the customer from entering. `get_referral_user` skips `c_` links.
- `send_welcome` with a code link calls `save_code_for` again (same result) and sends its text as a **separate HTML message** with a Buy button, after the normal welcome. `main_menu` does this when a saved code exists. Never put a code in a Markdown message: `_` breaks it.
- Typing: `dc:enter` clears the customer's `flow_state`, then sets `ENTER_DISCOUNT_CODE` with service and account. The text handler runs only for that step and not when the text starts with `/`, is a cancel word, or is one of the main-menu captions. After a good code: clear the step and send the confirmation. After a bad one: the reason, and stay in the step.
- `change_service_name` clears the step if it is `ENTER_DISCOUNT_CODE`, so the new name isn't read as a code.
- `topup_amount` and `topup_receipt_reprompt` ignore text starting with `/start`. `topup_cancel` runs for every step and says "top-up canceled", so it must show a neutral text (`«وارد کردن کد تخفیف لغو شد.»`) when the step was `ENTER_DISCOUNT_CODE`.
- Not enough balance with a working code: amount needed, the code is saved, that it is limited, and until when it is valid (Jalali date and time, Tehran). Without a code: today's text.
- End times are naive UTC: use `.replace(tzinfo=timezone.utc)` before `.timestamp()`.
- The final message adds the amount saved when a code was used.
- One text per `DiscountReason`; `channel_required` adds a join button to `https://t.me/<channel>`. Escape names and codes with `html.escape`.

- [ ] **Step 1: Failing tests.** Follow `tests/test_telegram_keyboard.py` and `tests/test_bot_access.py` for importing handlers with a fake bot.
  - the confirmation's button amount equals its "You pay" line; a refused code shows full price with the reason
  - link before joining: filter returns False, the code is saved, calling it twice keeps one row
  - `code_from_start`: `/start c_ABCD`, `/start 12`, `/start`, `None`
  - a saved code `A_B1` is sent with `parse_mode="html"`
  - each menu caption, `/start c_X` and `انصراف` are not taken as a code; `/start c_X` is not taken as a top-up amount or a receipt
  - a top-up from start to submitted receipt leaves the saved code in place
  - the code ends between confirmation and payment: balance unchanged, a new confirmation is shown, the button can be used again
  - the full-price confirmation with an unusable saved code still buys, and keeps the saved code
  - `check_channel` returns None on an exception and the full-price purchase still works
  - every `DiscountReason` has a text
- [ ] **Step 2:** See them fail, implement, run the full suite.
- [ ] **Step 3:** Commit `feat(bot): use discount codes when buying`.

**STOP. Report Stage C for review**, with all new Persian texts listed.

---

# Stage D: API and panel page

### Task 5: API

**Files:** Create `src/discount/router.py`, `tests/test_discount_router.py`. Modify `src/__init__.py` (include it next to `campaign_router`, after `app`, for the same import reason), `schemas.py`, `service.py`.

**Produces** (all with `Admin.get_current`):

| Route | Notes |
|---|---|
| `GET /discounts/` | `offset`, `limit` (1-100, default 20) → `{discounts, total}`; each row has `status`, `code`, `service_ids`, `uses`, `sales`, `cost`, `used_count` |
| `GET /discounts/usable` | active and scheduled offers for the campaign picker; declare it before `/{offer_id}` |
| `POST /discounts/`, `GET`/`PUT`/`DELETE /discounts/{offer_id}` | 404, 400, 409 as in spec section 11 |
| `POST /discounts/{offer_id}/pause`, `/resume` | |
| `GET /discounts/{offer_id}/results` | `{uses, customers, first_time_buyers, gross, code_discount, paid, codes_sent, codes_used_percent}`; the last two are null for shared offers |
| `GET /discounts/{offer_id}/uses` | paged, newest first |

- `uses`, `sales` (sum paid) and `cost` (sum code discount) come from **one grouped query** for the page, not one per row.
- `codes_sent` counts codes whose notification (same campaign and customer) has status `sent`.
- Uses whose order or customer was deleted still show, with empty fields.
- Saving a **new or changed** channel calls `get_chat_member(@channel, bot id)`; anything but administrator or creator is 400 with "Add the bot as an admin of @name first". A Telegram network failure is 400 "Could not reach Telegram, try again".

- [ ] **Step 1:** Failing tests: no token gives 401 on every route; validation limits; 409 on duplicate text; changed kind or code 400; sums after two uses; a deleted order still counted; channel refused when the bot isn't an admin; `sent` versus `pending` messages in `codes_sent`.
- [ ] **Step 2:** Implement, full suite, commit `feat(discount): admin API for offers and results`.

### Task 6: Discount Codes page

**Files:** Create `panel/src/pages/discounts/index.js`, `columns.js`, `discountFormat.js` (+ `.test.js`), `form/index.js`, `results/index.js`, `panel/src/services/discountService.js`. Modify `routes/index.js` (`discounts`, `discounts/new`, `discounts/:id/edit`, `discounts/:id/results`), `layout/MenuConfig.js` (after Campaigns, title `Discount Codes`, icon `sell`), `components/httpService/api.js` (`discounts`).

**Produces** in `discountFormat.js`: `offerSummary(values, services)`, `offerSchema` (Yup), `toPayload(values)`, `toFormValues(offer)`, `discountLabel(offer)`, `statusLabel(offer, now)`, `codeLink(botName, code)`, `generateCode()` (`crypto.getRandomValues`, same alphabet as the server).

Decisions:
- Follow `pages/campaigns` for layout, list, errors (`errorDetail`) and the `components/*` in use there. Spec section 10 gives the columns, sections, actions and the summary example.
- Server times have no zone: read them as UTC (`dayjs(value + 'Z')`), send `toISOString()`. Start and end include the time; use `MobileDateTimePicker` from the installed `@mui/x-date-pickers`.
- Empty optional numbers are sent as `null`, never `0`: an empty "maximum purchases" must not become a first-purchase offer.
- When editing: kind and code are read-only.
- Copy code link is hidden for personal offers, and disabled with a reason when the bot name is missing.
- Delete asks first; show the server's reason when it refuses.

- [ ] **Step 1:** Failing tests in `discountFormat.test.js`: the spec's summary example word for word; `toPayload` of empty fields; first-purchase switch on and off; round trip `toFormValues` → `toPayload` keeps the end time; schema errors for percent 0 and 101, end before start, max below min, no service chosen.
- [ ] **Step 2:** Implement. In `panel/`: `yarn test --watchAll=false` and `CI=true yarn build` both pass.
- [ ] **Step 3:** Commit `feat(panel): discount codes page`.

**STOP. Report Stage D for review.**

---

# Stage E: campaigns

### Task 7: Send codes in campaigns

**Files:** Modify `src/campaign/{schemas,service,router}.py`; panel `pages/campaigns/new/{index,ButtonBuilder,Preview,SendConfirm}.js`, `keyboardBuilder.js`, `campaignFormat.js`. Test: `tests/test_campaign_discount.py` and the existing panel tests.

**Consumes:** `issue_codes`, `offer_status`, `GET /discounts/usable`.

Decisions:
- `CampaignContent.discount_offer_id: Optional[int]`. With an offer, the message must contain `{discount_code}`. Without one, neither the message nor a button may contain it.
- Button data is exactly `dc:use:{discount_code}`; it is the only place in a button that gets filled.
- Length checks count 32 characters per `{discount_code}`, on the server and in `limitFor`.
- `create_campaign` loads the offer and refuses unknown, paused, ended and used-up ones (400). After `flush`, personal offers call `issue_codes` in the same transaction. Fill the code **before** the first name, so a customer named `{discount_code}` changes nothing. `campaign.message` and `campaign.keyboard` keep the placeholder.
- Build each recipient's keyboard as a new list; never change the shared one.
- `_ensure_not_duplicate` also compares `discount_offer_id`.
- `send_test` gets the offer's shared code, or `SAMPLE-CODE` for personal offers, and creates nothing.
- Panel: the picker also inserts `{discount_code}` at the cursor if missing; a "Use discount code" button action appears only with an offer; removing the offer flags leftover placeholders and buttons. `SendConfirm` warns when the offer hasn't started or has fewer uses left than recipients. Duplicate keeps the offer only if `usable` still lists it.

- [ ] **Step 1:** Failing tests: three recipients get three codes that match their own message and button; shared offer sends the same code; a test send creates no code; an insert error leaves no codes and no campaign; duplicate guard with a different offer allows sending; placeholder rules both ways; a message at the length limit; invite campaigns unchanged; `keyboardBuilder` round trip for the new action.
- [ ] **Step 2:** Implement. Full backend suite, panel tests and build.
- [ ] **Step 3:** Commit `feat(campaigns): send discount codes`.

**STOP. Report Stage E for review.** The reviewer then runs the security review and the end-to-end check; fixes come back as messages.
