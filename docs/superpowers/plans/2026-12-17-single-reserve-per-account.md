# One Reserve Per Account Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A customer can hold at most one reserve (a `paid` order on an account) per account, refused on the server with a clear bot message, and the bot shows what the next reserve is.

**Architecture:** The rule lives in `commerce.service._validate_order` (covers bot, admin API, stale buttons). A new `ReserveAlreadyExistsError` is caught in the bot's purchase handler. The account page reads the oldest paid order through one new helper.

**Tech Stack:** Python 3.9, SQLAlchemy 2.0, pyTelegramBotAPI, `unittest` with in-memory SQLite (no `match`, no `X | Y` types).

**Spec:** The audit in this conversation (no spec file). Reserve = `Order.status == paid` with `account_id` set; `process_paid_orders` leaves it paid while the account is enabled.

## Global Constraints

- A "reserve" only exists when `account_id` is set; new-account purchases (`account_id` NULL) are never limited.
- Do not edit committed Alembic revisions. No migration in this plan (no unique index).
- Tests: `Base.metadata.create_all(engine, tables=TABLES)` only, never without `tables=`.
- Bot copy is Persian, same tone as `NEW_ORDER_MAX_OPEN_ORDERS`.
- Touches money and Telegram handlers: run `backend-design:security-reviewer` before merging (CLAUDE.md rule).

## Review Focus

- Completing a reserve (`paid` → `completed` via `update_order_status`/`modify`) must NOT trip the new check.
- Modifying the existing paid order itself must not count it against itself (exclude its own id).
- Two paid orders already in the DB (legacy duplicates): the account page must show the oldest, not crash.
- Account with only `completed`/`canceled` orders can buy a new reserve.
- Another user's paid order on a different account does not block this account.

---

### Task 1: Server-side rule

**Files:**
- Modify: `src/commerce/exc.py`
- Modify: `src/commerce/service.py` (`_validate_order`, new helper next to `get_order`)
- Test: `tests/test_reserve_limit.py` (new, copy the `setUp` pattern of `tests/test_order_account_owner.py`)

**Interfaces:**
- Produces: `class ReserveAlreadyExistsError(EloraApplicationError, Exception)` with `__init__(self, order_id: int = 0)` setting `self.order_id`.
- Produces: `get_reserved_order(db: Session, account_id: int, exclude_order_id: Optional[int] = None) -> Optional[Order]`: the oldest `paid` order of that account by `created_at`, then `id`; `None` if `account_id` is falsy.

- [ ] **Step 1: Write failing tests** in `tests/test_reserve_limit.py`, using a paid, zero-total order helper (`OrderCreate(user_id=1, total=0, total_discount_amount=0, duration=30, status=OrderStatus.paid)`):
  - `test_second_paid_order_on_same_account_is_refused`: first order on account 10 succeeds; second raises `ReserveAlreadyExistsError`; `Order` count stays 1.
  - `test_order_without_account_is_never_limited`: two paid orders with `db_account=None` both succeed.
  - `test_completed_order_does_not_block`: first order set to `OrderStatus.completed` directly, second paid order on account 10 succeeds.
  - `test_other_account_is_not_blocked`: user 1 gets a second account 11; paid orders on 10 and 11 both succeed.
  - `test_completing_the_reserve_is_allowed`: create paid order, then `service.update_order(db, db_order, OrderModify(account_id=10, duration=30, total=0, total_discount_amount=0, status=OrderStatus.completed))` succeeds (no self-block).
  - `test_get_reserved_order_returns_oldest`: insert two paid `Order` rows directly with different `created_at`; assert the older id is returned, and `exclude_order_id` skips it.
- [ ] **Step 2: Run** `python -m unittest tests.test_reserve_limit -v`. Expected: FAIL (ImportError on `ReserveAlreadyExistsError`).
- [ ] **Step 3: Add the exception** in `src/commerce/exc.py`, message `"This account already has a reserved order"`, same style as `AccountOwnershipError`.
- [ ] **Step 4: Add `get_reserved_order`** in `src/commerce/service.py` as a plain query: filter `Order.account_id == account_id`, `Order.status == OrderStatus.paid`, optional `Order.id != exclude_order_id`, order by `Order.created_at, Order.id`, `.first()`.
- [ ] **Step 5: In `_validate_order`**, right before the balance check (the `if (db_order.status == OrderStatus.paid and modify is None) or (modify and modify.status == OrderStatus.paid)` block), add: when that condition holds and the target `account_id` (computed at the top of the function) is truthy, call `get_reserved_order(db, account_id, exclude_order_id=db_order.id)` and raise `ReserveAlreadyExistsError(existing.id)` if found. Place it inside the existing block, before the balance check, so no money moves when refused.
- [ ] **Step 6: Run** `python -m unittest tests.test_reserve_limit tests.test_order_account_owner tests.test_money_races tests.test_purchase_guards -v`. Expected: all PASS. If an existing test stacks paid orders on one account, fix that test's setup, not the rule.
- [ ] **Step 7: Commit** `git add src/commerce tests/test_reserve_limit.py && git commit -m "refuse a second reserve order on one account"`.

### Task 2: Bot refusal message

**Files:**
- Modify: `src/telegram/user/messages.py`, `src/telegram/user/user_handlers.py`
- Test: `tests/test_reserve_limit_bot.py` (new; mirror how `tests/test_purchase_guards.py` or `tests/test_discount_bot.py` drives `buy_service_step_2`; read one first)

**Interfaces:**
- Consumes: `ReserveAlreadyExistsError` from `src.commerce.exc` (Task 1).
- Produces: `messages.RESERVE_ALREADY_EXISTS` (str, Persian, no format args): tells the customer an account can have one reserve at a time and a new one can be ordered after the current reserve becomes active.

- [ ] **Step 1: Write failing test** `test_second_reserve_tap_shows_refusal`: patch `utils.place_paid_order_once` to raise `ReserveAlreadyExistsError`, call `buy_service_step_2` with a fake callback, assert `bot.edit_message_text` was called with `text=messages.RESERVE_ALREADY_EXISTS` and nothing else was charged.
- [ ] **Step 2: Run it.** Expected: FAIL (AttributeError / unhandled error).
- [ ] **Step 3: Add `RESERVE_ALREADY_EXISTS`** to `messages.py`; **import and catch `ReserveAlreadyExistsError`** in `buy_service_step_2` ([user_handlers.py:594](../../../src/telegram/user/user_handlers.py:594) area) with an `except` that edits the message with that text, `parse_mode="html"`.
- [ ] **Step 4: Guard earlier in `recharge_service_1`** ([user_handlers.py:447](../../../src/telegram/user/user_handlers.py:447)): after the account is loaded, if `utils.get_reserved_order(account_id)` (Task 3) is set, `bot.answer_callback_query(call.id, text=..., show_alert=True)` with the same text and return. Add its test (`test_recharge_step_1_blocks_when_reserve_exists`).
- [ ] **Step 5: Run** the new tests and `python -m unittest discover -s tests -p "test_*.py"`. Expected: PASS.
- [ ] **Step 6: Commit** `git commit -m "tell customers a reserve already exists"`.

> Task 2 Step 4 needs `utils.get_reserved_order` from Task 3. Do Task 3's helper step first, or run Task 3 before Task 2 Step 4.

### Task 3: Show the next reserve

**Files:**
- Modify: `src/telegram/utils.py`, `src/telegram/user/user_handlers.py` (`account_detail`), `src/telegram/user/keyboard.py`, `src/telegram/user/messages.py`
- Test: `tests/test_reserve_limit_bot.py`

**Interfaces:**
- Produces: `utils.get_reserved_order(account_id: int) -> Optional[Order]` wrapping `commerce_service.get_reserved_order` inside `GetDB()`, same style as `utils.get_orders`.
- Produces: `messages.RESERVED_SERVICE_DETAIL` with fields: service name, duration days, traffic, order date (Jalali via `utils.get_jalali_date`).

- [ ] **Step 1: Write failing tests**: `test_account_detail_shows_oldest_reserve` (two legacy paid orders, text contains the older one's service name and duration), and `test_account_detail_without_reserve_shows_prompt` (text contains `NO_RESERVED_SERVICE`).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Add `utils.get_reserved_order`.**
- [ ] **Step 4: In `account_detail`** replace the `db_orders[0]` block ([user_handlers.py:767](../../../src/telegram/user/user_handlers.py:767)) with one `get_reserved_order` call; build `reserved_service_detail` from the order's service name, `duration`, `utils.get_readable_size(order.data_limit)` and `created_at`; keep `has_reserved_service = order is not None` and the fallback `NO_RESERVED_SERVICE`. Fall back to the plain label when `service_id` is 0 or the service is gone.
- [ ] **Step 5: In `keyboard.py`** replace both `utils.get_orders(... status=paid ...)` checks ([keyboard.py:98](../../../src/telegram/user/keyboard.py:98)) with `utils.get_reserved_order(account.id)`; `my_account` already takes `has_reserved_service`.
- [ ] **Step 6: Run** the full suite `python -m unittest discover -s tests -p "test_*.py"` and `python -m black src tests`. Expected: PASS, no diff left.
- [ ] **Step 7: Commit** `git commit -m "show the next reserve on the account page"`.

---

## Self-review

- Coverage: server rule (T1), refusal text and early guard (T2), visibility with oldest-first (T3), all five Review Focus lines have a test (self-block and completion in T1, legacy duplicates and no-reserve in T3, other account and completed in T1).
- Types: `get_reserved_order` is `(db, account_id, exclude_order_id)` in `commerce.service` and `(account_id)` in `telegram.utils`; the two names are used consistently.
- Deliberately out of scope: unique partial index (needs duplicate cleanup first), fixing newest-first activation order in `process_paid_orders` (a separate, small follow-up), admin-panel bypass.
