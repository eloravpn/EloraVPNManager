# Activity Log Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record every business event and every use of the customer bot in a searchable log in the panel, clean it up daily, and stop the Telegram copies of customer notices.

**Architecture:** A leaf package `src/activity/` owns one table and two write functions: `record()` joins the caller's transaction, `record_now()` writes on its own and never raises. Services call `record()` just before their existing commit. A TeleBot class middleware writes bot activity. The panel reads through one keyset-paged endpoint.

**Tech Stack:** Python 3.9, FastAPI 0.125, Pydantic v1, SQLAlchemy 2.0, Alembic, PostgreSQL full-text search, pyTelegramBotAPI 4.12.0, APScheduler, React 18, MUI 5.

**Spec:** `docs/superpowers/specs/2026-12-25-activity-log-design.md`

## Global Constraints

- Python 3.9 and Pydantic v1 syntax. No new dependency. Panel: MUI 5, yarn.
- `src/activity/` never imports `src.telegram` or `src.app`. Its `models`, `actor` and `service` modules import only `src.database`, `src.users.models`, `src.logger` and each other.
- Never recorded: passwords, tokens, x-ui credentials, private keys, subscription links, account UUIDs, receipt files, card numbers, typed message text, IP addresses, the text of an exception (class name only).
- `amount` is set only when the balance changes, signed as it changes. A submitted or refused amount goes in `details` and `summary`.
- `created_at` is naive UTC. Summaries are one English line of at most 500 characters.
- Never edit `.env` or a committed Alembic revision. The repository is public: no production figures, no customer data.
- Never run bots or jobs on copied live data. Use `ELORA_CHECK_MODE=1`.
- Each task ends with the whole suite green, `python -m black src tests main.py`, and a commit whose message ends with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- In this worktree `python` is `../../../.venv/Scripts/python.exe`. **Suite** below means `python -m unittest discover -s tests -p "test_*.py"`.

## Decisions made in this plan

- The "last 30 days unless searching by a number" rule lives in the panel. The API filters only by what it is given.
- `GET /api/activity/actions` returns the event names and labels, so the panel's filter and the backend cannot drift apart. It is read-only and needs a signed-in admin.
- An edit that changes nothing writes no entry.
- The refresh of a customer's Telegram name on each message (`update_user_info`) is not an event. It would add one entry per message.
- `order.refused` and the bot result of a purchase are set in one place, `place_paid_order`, not in the money code.
- Order numbers and the like are `BigInteger` in the log: a forged button can hold a number too large for `Integer`.

## Review Focus

1. A log entry must not change what money code does: a rolled-back action leaves no `event` row, and a duplicate or reserve conflict still raises its own error. (Task 4)
2. Text a customer controls (NUL characters, lone surrogates, 10,000 characters, search input such as `a & | :*`) neither breaks an action nor a search. (Tasks 1, 2)
3. A worker thread is reused: a job or update without an actor must not inherit the previous one's name. (Tasks 1, 8)
4. A log database failure must not lock the admin out of sign-in, silence an alert, or stop a bot reply. (Tasks 6, 7, 8)
5. Bad retention values in the settings table must never delete anything younger than 7 days. (Task 3)

## Files

| File | Responsibility |
|---|---|
| `src/activity/models.py` | `ActivityLog` table |
| `src/activity/actions.py` | every action and its label |
| `src/activity/text.py` | cleaning and search normalising |
| `src/activity/actor.py` | who is acting |
| `src/activity/changes.py` | old and new values, per subject |
| `src/activity/service.py` | `record`, `record_now`, `search` |
| `src/activity/settings.py`, `schemas.py`, `router.py` | retention settings, API |
| `src/activity/bot.py` | middleware, button list, result reporting |
| `src/jobs/activity_jobs.py` | daily cleanup |
| `panel/src/pages/activity/`, `panel/src/services/activityService.js`, `panel/src/pages/settings/add_edit/ActivityLog.js` | page and settings tab |
| `tests/test_activity_*.py` | one file per task; `test_activity_complete.py` guards future features |

---

### Task 1: Core — table, `record`, actor

**Files:**
- Create: `src/activity/{__init__,models,actions,text,actor,changes,service}.py`, `src/migration/alembic/versions/c4a8e1f7d3b9_add_activity_log.py`, `tests/test_activity_core.py`, `tests/test_activity_complete.py`
- Modify: `src/admins/schemas.py`; `tests/topup_db.py`, `tests/campaign_db.py` and the test files with their own table lists (`test_bot_access`, `test_forward_report`, `test_order_account_owner`, `test_phase3_screens`, `test_reserve_limit`, `test_users_list`): add `ActivityLog.__table__`

**Interfaces — produces:**

```python
# models.py: class ActivityLog, __tablename__ = "activity_log"
# actions.py
EVENTS: Dict[str, str]        # {"order.paid": "Order paid", ...}: every business action of the spec
BOT_ACTIONS: Dict[str, str]   # bot.start, bot.command, bot.menu, bot.button, bot.text, bot.file
# text.py
def clean(value: Optional[str], limit: int) -> Optional[str]
def search_words(text: str) -> List[str]
# actor.py
class Actor(NamedTuple): type: str; name: Optional[str]     # type: customer | admin | system
def current(db: Optional[Session] = None) -> Actor          # db.info["actor"], else context, else Actor("system", None)
def set_actor(actor: Optional[Actor]) -> Token
def reset_actor(token: Token) -> None
def acting(type_: str, name: Optional[str])                 # context manager
def as_job(name: str)                                       # decorator: runs the job as Actor("system", name)
# changes.py
def snapshot(subject: str, row) -> dict
def diff(subject: str, before: dict, after) -> dict         # after: row or dict; {} when nothing changed
# service.py
def record(db, action, *, user_id=None, telegram_id=None, order_id=None, payment_id=None,
           account_id=None, amount=None, result="ok", summary="", details=None, created_at=None) -> None
def record_now(action, *, db=None, actor: Optional[Actor] = None, **fields) -> None
```

- [ ] **Step 1: Write the failing tests** in `test_activity_core.py`. Use an in-memory engine with a `StaticPool` and `sessionmaker(autoflush=False, expire_on_commit=False)`, as production does.

```python
def test_record_joins_the_callers_transaction(self):
    record(self.db, "order.paid", user_id=1, order_id=7, amount=-100, summary="Order 7")
    self.db.rollback()
    self.assertEqual(self.rows(), [])

def test_record_fills_customer_and_actor(self):
    with acting("admin", "boss"):
        record(self.db, "order.paid", user_id=1, summary="Order 7")
    self.db.commit()
    row = self.rows()[0]
    self.assertEqual((row.kind, row.actor_type, row.actor_name, row.user_name, row.telegram_id),
                     ("event", "admin", "boss", "Sara K", 111))

def test_content_never_fails(self):
    record(self.db, "order.paid", summary="a\x00b\ud800" + "x" * 10_000,
           details={"when": datetime(2026, 1, 4), "price": Decimal("1.5"), "bad": "\x00\ud800", "o": object()})
    self.db.commit()
    row = self.rows()[0]
    self.assertEqual(len(row.summary), 500)
    self.assertNotIn("\x00", json.dumps(row.details) + row.summary)
    row.summary.encode("utf-8"); json.dumps(row.details, ensure_ascii=False).encode("utf-8")

def test_persian_and_arabic_forms_match(self):
    self.assertEqual(search_words("علي كريم ٣٤۵"), search_words("علی کریم 345"))
    self.assertEqual(search_words("Sara_X (@s-x)"), ["sara", "x", "s", "x"])

def test_actor_does_not_leak(self):
    @as_job("expire")
    def job(): self.assertEqual(current(), Actor("system", "expire")); raise ValueError
    with self.assertRaises(ValueError): job()
    self.assertEqual(current(), Actor("system", None))

def test_diff_shows_listed_fields_and_only_names_the_rest(self):
    self.assertEqual(diff("host", {"port": 1, "password": "old"}, {"port": 2, "password": "new"}),
                     {"changed": {"port": [1, 2]}, "also_changed": ["password"]})
    self.assertEqual(diff("host", {"port": 1}, {"port": 1}), {})

# commit patched to raise OperationalError: no exception, and the statement's text is not in the server log
def test_record_now_never_raises_and_logs_the_class_only(self): ...
# another pending row stays in db.new, and no User enters db.identity_map
def test_record_does_not_flush_or_load_the_user(self): ...
```

- [ ] **Step 2: Run** `python -m unittest tests.test_activity_core`. Expected: `ModuleNotFoundError: src.activity`.

- [ ] **Step 3: Implement the model.** Columns as in the spec's Storage table. `id` is `BigInteger().with_variant(Integer, "sqlite")`: a plain `BigInteger` key does not count up on SQLite, and the `IntegrityError` would look like a reserve conflict. `details` is generic `JSON`. `kind` String(8), `action` String(64), `actor_type` String(16), `actor_name` and `user_name` String(256), `result` String(8), `summary` String(500), `search_text` Text. No foreign key, check or unique constraint. The plain indexes go in `__table_args__`; the full-text index goes only in the migration, because SQLite cannot create it.

- [ ] **Step 4: Implement the rest.**
  - `kind` is `bot` when the action is in `BOT_ACTIONS`, otherwise `event`. `bot.check_failed` is an event.
  - `record` reads the customer with a **column query** inside `db.no_autoflush`, by `user_id` or else `telegram_id`. Loading the `User` object would leave a stale balance in the session.
  - `record` cleans every string (drop NUL, replace surrogates, cut to the column), converts `details` recursively (dates to ISO, enums to values, anything else unknown to `str`), and builds `search_text` from summary, `details["reason"]`, customer name and Telegram username.
  - `search_words`: NFKC, lower case, drop combining marks, map `ي ى→ی`, `ك→ک`, `أ إ آ→ا`, `ة→ه` and both Persian and Arabic digits to 0-9; every other character that is not a letter or digit is a space.
  - `record_now` takes the actor from its `actor` argument, else from `current(db)` of the **caller's** session: its own session has no actor.
  - `record_now` opens its own session on `db.get_bind()` when `db` is given, else `GetDB()`; commits; catches every exception and logs its class name.
  - `Admin.get_current` sets `db.info["actor"] = Actor("admin", username)` before it returns. `tests/test_jwt.py` passes `db=None`, so guard for that.
  - `changes.py` holds one `(shown, named)` pair per subject:

| Subject | Old and new values shown | Named only |
|---|---|---|
| `customer` | username, first_name, last_name, telegram_username, enable, banned, force_join_channel | description, phone_number, telegram_chat_id |
| `account` | email, host_zone_id, service_title, data_limit, ip_limit, started_at, expired_at, enable | uuid, user_title |
| `order` | status, account_id, service_id, duration, data_limit, ip_limit, total, total_discount_amount | |
| `payment` | status, total, method, payment_account_id, paid_at, verify | |
| `service` | name, duration, data_limit, ip_limit, price, discount, enable | host_zones |
| `payment_account` | bank_name, enable, min_payment_for_bot, max_daily_transactions, min_payment_amount, max_daily_amount, bonus_threshold, bonus_percent | card_number, account_number, shaba, owner_name, owner_family, payment_notice |
| `host` | name, host_zone_id, port, enable, master, type | domain, ip, username, password, api_path |
| `zone` | name, description, max_account, enable | |
| `inbound` | remark, host_id, port, enable, develop, security, type | domain, request_host, sni, address, path, key, flow |
| `inbound_config` | remark, inbound_id, port, enable, develop, security, network, type | domain, host, sni, address, path, pbk, sid, spx, finger_print, alpn |
| `discount` | every name in `_OFFER_FIELDS` of `src/discount/service.py` | |
| `auto_message` | enabled, offer_id, days, repeat_days, daily_limit | message |
| `notification` | approve, status, type, level | message, keyboard, photo_url |

`snapshot` turns a list of rows (`host_zones`) into sorted ids.

- [ ] **Step 5: Write the migration.** `down_revision = "b7d2f4a9c6e1"`. One new table and its indexes; on PostgreSQL also:

```sql
CREATE INDEX ix_activity_log_search ON activity_log USING gin (to_tsvector('simple'::regconfig, search_text))
```

`order_id`, `payment_id` and `account_id` indexes are partial (`WHERE ... IS NOT NULL`). `downgrade` drops the table.

- [ ] **Step 6: Write `test_activity_complete.py`.** Four tests, driven by three dictionaries in the file:
  - `ROUTES: Dict[Tuple[str, str], Union[Tuple[str, ...], str]]` maps `(method, path)` to its actions or to a reason. Key by path: endpoint names repeat. The test reads `src.app.routes`, takes every POST, PUT, PATCH and DELETE, and fails on a missing or stale key.
  - `JOBS: Dict[str, ...]` maps a function name the same way. Find jobs by parsing `src/jobs/*.py` and `src/club/jobs.py` with `ast` for `scheduler.add_job(func=...)`: disabled jobs never register.
  - `NOT_YET: Set` holds what later tasks cover. Fill it now with everything that is not an exception. Tasks 3 to 7 shrink it.
  - Every action literal passed to `record(` or `record_now(` in `src` is in `EVENTS` or `BOT_ACTIONS`.

  Exceptions with a reason: `POST /api/campaigns/preview_count` and `POST /api/middleware/hosts/{host_id}/test-connection` (change nothing), `POST /api/campaigns/test_send` and `POST /api/auto-messages/{kind}/test` (a test message to the admin), `POST /api/monitoring-results/` (machine data), `POST /api/club/profile` (reads only). Jobs: `sync_new_accounts`, `sync_accounts_traffic` (copy state to the servers), `process_pending_notifications`, `used_traffic_notification_job`, `expire_time_notification_job`, `run_auto_messages` (customer messages, listed under Notifications), `run_topup_sweeper` (drops abandoned conversations).

- [ ] **Step 7: Run** the suite, then `python -m unittest tests.test_migration_heads`. Expected: PASS, one head.
- [ ] **Step 8: Commit** `feat: activity log table and the way to write to it`.

---

### Task 2: Search API

**Files:** Create `src/activity/{schemas,router}.py`, `tests/test_activity_search.py`. Modify `src/activity/service.py`, `src/__init__.py`.

**Interfaces — produces:**

```python
def search(db, *, kind=None, action=None, actor_type=None, result=None, user_id=None, order_id=None,
           payment_id=None, account_id=None, start_date=None, end_date=None, q=None,
           cursor=None, limit=50) -> Tuple[List[ActivityLog], Optional[str]]
```

`GET /api/activity` takes the same names and returns `{"items": [...], "next": str | null}`. `GET /api/activity/actions` returns `[{"action", "label", "kind"}]`. `limit` is 1 to 100. `q` is at most 200 characters: PostgreSQL refuses very long words. `end_date` is exclusive, as in the money report, and both dates go through the existing `naive_utc`.

- [ ] **Step 1: Write the failing tests:** each filter alone; two together; `q="sar kar"` finds "Sara Karimi", `q="ara"` finds nothing; `q="a & | :* ' \\ %"` returns 200; `q="!!!"` (no words left) returns nothing, not everything; 120 rows of which 60 share one `created_at` come back over three pages with no gap or repeat; a new row between two pages does not shift them; a broken cursor is 422; `limit=101` and a `q` of 201 characters are 422; no token is 401 on both routes.
- [ ] **Step 2: Run** `python -m unittest tests.test_activity_search`. Expected: FAIL, no `search`.
- [ ] **Step 3: Implement.** Order by `created_at DESC, id DESC`. The cursor is `<created_at isoformat>_<id>`, applied as `tuple_(created_at, id) < tuple_(...)`; fetch `limit + 1` to know whether there is more. On PostgreSQL match

```python
func.to_tsvector(literal_column("'simple'::regconfig"), ActivityLog.search_text).op("@@")(
    func.to_tsquery(literal_column("'simple'::regconfig"), " & ".join(f"{w}:*" for w in words)))
```

  `words` comes from `search_words`, so it holds letters and digits only. The expression must equal the index's. On other databases use `(" " + search_text) LIKE "% word%"` per word. Register the router in `src/__init__.py` beside `referral_router`.
- [ ] **Step 4: Run** the suite. Expected: PASS.
- [ ] **Step 5: Check on PostgreSQL**, as SQLite proves nothing about the real search. This needs Docker. Run `docker compose -f deploy/compose.dev.yaml up -d --wait`, create a separate empty database there, and set `SQLALCHEMY_DATABASE_URL` for the command only.
  - `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head` succeed.
  - "علي" finds "علی"; Persian digits find 345; `a & | :*`, `1e5` and 200 letters without a space do not fail.
- [ ] **Step 6: Commit** `feat: search the activity log`.

---

### Task 3: Retention settings and daily cleanup

**Files:** Create `src/activity/settings.py`, `src/jobs/activity_jobs.py`, `tests/test_activity_cleanup.py`. Modify `src/activity/{router,schemas}.py`, `src/config_setting/{router,service}.py`, `tests/test_activity_complete.py`.

**Interfaces — produces:**

```python
SETTING_KEYS = {"bot_days": "ACTIVITY_BOT_DAYS", "event_days": "ACTIVITY_EVENT_DAYS"}
class ActivitySettings(BaseModel): bot_days: int = 90; event_days: int = 730   # 0, or 7 to 3650
def load_settings(db) -> ActivitySettings
def save_settings(db, settings) -> None
def clean_activity_log(now: Optional[datetime] = None) -> None                 # the job
```

- [ ] **Step 1: Write the failing tests:**
  - PUT 0, 7 and 3650 are accepted; -1, 1, 6, 3651, `"abc"`, `true` and 7.5 are 422; GET returns what was saved.
  - Both keys are missing from `GET /api/settings`.
  - Stored `"abc"`, `-5`, `3` and a missing key each load as the default, with a log line for all but the missing one; a stored 9999 loads as 3650.
  - With defaults: a 91-day bot row goes, an 89-day one stays; a 731-day event goes, a 91-day event stays. With 0 nothing goes. With 7, a row of 6 days and 23 hours stays.
  - 12,000 old rows go in three batches (count the commits), and one `log.cleaned` entry holds `{"bot": 12000, "event": 0}`. A run that deletes nothing writes no entry.
  - An error is logged and does not leave the job.
  - Saving a changed setting writes `settings.edited` with the key in `details["key"]` and **no value**; saving the same value writes nothing; deleting a key writes one.
- [ ] **Step 2: Run** `python -m unittest tests.test_activity_cleanup`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `set_setting` and `delete_setting` in `src/config_setting/service.py` call `record(db, "settings.edited", ...)` before their commit, only when the serialized value changed. This covers `/settings`, `/settings/bulk` and `/referral/settings`.
  - Hide the keys in `list_configs` as `REFERRAL_KEYS` is.
  - Delete with `WHERE id IN (SELECT id ... WHERE kind = ... AND created_at < cutoff ORDER BY created_at, id LIMIT 5000)`, which uses the `(kind, created_at, id)` index, and commit after each batch.
  - Register with `trigger="cron", hour=3, minute=30, timezone=TEHRAN`, `max_instances=1`, wrapped in `as_job("activity cleanup")`. `TEHRAN` as in `src/jobs/auto_message_jobs.py`.
- [ ] **Step 4: Cover in `test_activity_complete`** the five settings routes, `PUT /api/activity/settings` and the job. Run the suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat: how long the activity log is kept`.

---

### Task 4: Orders, payments and balance

**Files:** Modify `src/commerce/service.py`, `src/club/service.py`, `src/club/jobs.py`, `src/telegram/utils.py`, `tests/test_activity_complete.py`. Create `tests/test_activity_money.py`.

**Interfaces — consumes:** `record`, `record_now`, `snapshot`, `diff`, `as_job` from Task 1.

Every call is `record(db, ...)` at the point given. "Before X" means directly before it, inside the same `try`.

| Function | Action | Where and when |
|---|---|---|
| `_process_order` | `order.paid` if the status is paid, else `order.created` | first statement. Decide on the **status**, not on `sub_total > 0`: a free order counts. `amount = -sub_total` when paid |
| `update_order` | `order.edited` + diff | `snapshot` before the claim, which is a direct `UPDATE`; then `db.refresh(db_order)`, record, `db.commit()` |
| `_book_payment_and_order` | `payment.paid` (amount `credit`) or `payment.created`, when there is a payment; then `order.paid` (amount `-debit`) or `order.created` | before the last `db.flush()`. This covers `pay_order` and `create_payment_with_order` |
| `complete_order` | `order.completed`, `details.by_hand` | before `db.commit()`, with the local `account_id` |
| `cancel_order` | `order.canceled`, amount = refund, reason | before `if refund > 0`: `create_transaction` commits |
| `refund_order` | `order.refunded`, amount = `data.amount`, reason; and `account.disabled` | before `create_transaction`. The second only if the account was enabled until now |
| `create_payment` | `payment.paid` (amount `total`) or `payment.created` | inside the `try`, before `process_payment` |
| `update_payment` | `payment.paid`, `payment.canceled` or `payment.edited` by the new status, + diff | `snapshot` before the claim; record before `process_payment` and before the other branch's `db.commit()`. Do not refresh first: the fields set after the claim are not flushed yet and would be lost. A bot top-up goes through Task 5 instead |
| `set_payment_verify` | `payment.verified` / `payment.unverified` | before `db.commit()`, only when it changed |
| `reverse_payment` | `payment.reversed`, amount = `-taken`, reason | before `db.commit()` |
| `add_manual_transaction` | `balance.bonus` or `balance.adjusted` by type, amount, reason | inside the `try`, before `create_transaction` |
| `club.create_score` | `balance.reward`, amount = score × `CLUB_SCORE_PRICE`, `details.campaign` = `campaign_key` | before `create_transaction` |
| `create_service`, `update_service`, `remove_service` | `service.created` / `.edited` + diff / `.deleted` | created: after an added `db.flush()`. All before `db.commit()` |
| `create_payment_account`, `update_payment_account`, `remove_payment_account` | `payment_account.*` | the same. The summary names the bank, never a card or owner |

In `src/telegram/utils.py`, wrap the body of `place_paid_order` so that an `EloraApplicationError` calls `record_now("order.refused", telegram_id=chat_id, account_id=account_id or None, result="refused", details={"reason": type(error).__name__, "service_id": service_id})` and is raised again. By then `create_order` has rolled back. A refused discount code that falls back to the full price is not a refusal.

Summaries name the thing first: `Order 812 paid, 1 month, 200,000`. Free tests say `free test`: the service is `config.TEST_SERVICE_ID`.

- [ ] **Step 1: Write the failing tests** on `tests.test_ledger_corrections.LedgerCase`. A helper asserts the exact list of `(action, order_id, payment_id, account_id, amount)` after each of: a paid order; a free paid order; an unpaid order; an edit and an edit that changes nothing; pay with a payment; payment with order, paid and pending; complete; cancel unpaid and cancel paid; full refund that turns the service off, and one whose account was already off; payment created, edited, paid, canceled; verify twice (one entry); reverse with a bonus; manual bonus and adjustment; club reward; service and bank account created, edited, deleted. Then:

```python
def test_a_refused_action_leaves_no_event(self): ...       # not enough balance: NoEnoughBalanceError, zero rows
def test_duplicate_request_still_says_so(self): ...        # DuplicateRequestError on the second call, one row
def test_second_reserve_still_says_so(self): ...           # ReserveAlreadyExistsError, no second row
def test_balance_equals_logged_amounts(self): ...          # the sum of amount equals User.balance after a mixed run
def test_refused_purchase_in_the_bot(self): ...            # one order.refused row, reason "NoEnoughBalanceError"
def test_edits_are_still_saved(self): ...                 # edited order and payment, read again in a fresh session
def test_no_card_number_in_any_row(self): ...              # card, shaba and owner absent from summary, details, search_text
```

- [ ] **Step 2: Run** `python -m unittest tests.test_activity_money`. Expected: FAIL, empty lists.
- [ ] **Step 3: Implement** the table. Wrap `run_campaigns` in `as_job("campaigns")`.
- [ ] **Step 4: Run** the suite, shrink `NOT_YET`. Expected: PASS, including `test_money_races`.
- [ ] **Step 5: Commit** `feat: record orders, payments and balance changes`.

---

### Task 5: Top-ups and the payment bot

**Files:** Modify `src/topup/{service,config,accounts}.py`, `src/telegram/topup/handlers.py`, `src/jobs/topup_jobs.py`, `tests/test_activity_complete.py`. Create `tests/test_activity_topup.py`.

| Function | Action | Where and when |
|---|---|---|
| `submit_topup` | `topup.submitted`, `details.submitted` | inside the existing `try`: `db.flush()`, record, commit. The flush can raise the open-top-up `IntegrityError`, so it must be inside |
| `approve_topup` | `topup.approved`, amount = `amount + bonus`, details submitted, final, bonus | before `db.commit()` |
| `reject_topup` | `topup.canceled` if `user_id` is given, else `topup.rejected`; reason | before `db.commit()`. Read the owner with a column query |
| `set_bonus_rule`, `AccountAdmin.toggle_status` | `payment_account.edited` + diff | before `db.commit()`. `BonusAuditLog` stays |
| `post_admin_card` | `topup.card_failed` | `record_now` after the alert to the admin |
| `run_stale_topup_reminder` | `topup.waiting`, `details.count`, oldest `payment_id` | `record_now` after the message was sent |

The payment bot has no middleware. In `src/telegram/topup/handlers.py`, a decorator `by_payment_admin` runs `topup_admin_callback`, `topup_account_callback`, `topup_account_text`, `topup_admin_adjust_text` and `topup_admin_reject_text` in `acting("admin", str(update.from_user.id))`. Wrap `run_stale_topup_reminder` in `as_job("top-up reminder")`.

- [ ] **Step 1: Write the failing tests:** each row above; approve as submitted, adjusted, and from the panel (`actor_name` is the panel user); a second open top-up still raises `OpenTopupExists` and leaves one row; approving twice leaves one `topup.approved`; a stranger tapping an admin button leaves none; the receipt file id is in no row.
- [ ] **Step 2: Run** `python -m unittest tests.test_activity_topup`. Expected: FAIL.
- [ ] **Step 3: Implement**, shrink `NOT_YET`, run the suite. Expected: PASS.
- [ ] **Step 4: Commit** `feat: record top-ups and payment bot decisions`.

---

### Task 6: Order, account and ledger jobs

**Files:** Modify `src/jobs/{order_jobs,account_jobs,ledger_jobs}.py`, `src/accounts/service.py`, `tests/test_activity_complete.py`. Create `tests/test_activity_jobs.py`.

| Place | Action | Where and when |
|---|---|---|
| `create_account` | `account.created` | after an added `db.flush()`, before `db.commit()` |
| `remove_account` | `account.deleted` | before `db.commit()` |
| `process_paid_orders`, renewal | `account.extended`, order and account id, diff | after `reset_traffic()` (it commits) and directly before `update_account()` |
| `_notify_waiting_for_capacity` | `order.waiting_capacity` | directly before `create_notification`, which commits both |
| `process_paid_orders`, `except` | `order.failed`, result `failed`, `details.error` = class name | see below |
| `_apply_or_lift_ban` | `account.disabled` / `account.enabled`, reason `customer banned` / `ban lifted` | before `update_account_status` |
| `_review_account` | `account.expired`, reason `time` / `traffic` | before `update_account_status` |
| `check_ledger` | `ledger.mismatch`, result `failed`, numbers of balances and orders | `record_now` after the alert |

Stuck orders: `_report_failed_order(db, order_id, error)` sends the alert only when that order has no `order.failed` entry in the last 24 hours, and calls `record_now` **after** the alert. If the log cannot be read or written, the alert is sent: it may repeat, but it is never lost. Use the local `order_id`: `db_order` may be unusable after the rollback.

Wrap the four functions in `as_job`: `process_paid_orders` ("orders"), `run_review_account_jobs` ("account review"), `run_remove_disabled_accounts_jobs` ("account removal"), `check_ledger` ("ledger check").

- [ ] **Step 1: Write the failing tests:** a new purchase gives `account.created`, `order.completed`; a renewal gives `account.extended`, `order.completed` and no `account.edited` or `account.traffic_reset`; an order that fails on 5 runs gives 1 alert and 1 entry, and a second one 25 hours later; two failing orders give one each; a log that cannot be written, and one that cannot be read, still alerts; capacity waits once; expiry by time, by traffic; ban and lift; removal; ledger mismatch and a clean ledger (none). Every row has actor `system` and the job's name.
- [ ] **Step 2: Run** `python -m unittest tests.test_activity_jobs`. Expected: FAIL.
- [ ] **Step 3: Implement**, shrink `NOT_YET`, run the suite. Expected: PASS.
- [ ] **Step 4: Commit** `feat: record what the jobs do, and report a stuck order once a day`.

---

### Task 7: Panel actions

**Files:** Modify `src/users/service.py`, `src/accounts/{service,router}.py`, `src/discount/service.py`, `src/campaign/service.py`, `src/auto_message/service.py`, `src/notification/{service,router}.py`, `src/hosts/service.py`, `src/inbounds/service.py`, `src/inbound_configs/service.py`, `src/middleware/router.py`, `src/telegram/admin/admin_handlers.py`, `src/admins/router.py`, `src/__init__.py`, `tests/test_activity_complete.py`. Create `tests/test_activity_panel.py`.

All go before the existing commit; a `created` entry follows an added `db.flush()`; an edit uses `snapshot` first and `diff` after the fields are set.

| Place | Action |
|---|---|
| `create_user` | `customer.registered`, `details.inviter_id` |
| `update_user` | `customer.banned` / `customer.unbanned` when `banned` changed; `customer.edited` for the other fields |
| `remove_user` | `customer.deleted` |
| `modify_account` (router) | before `update_account`: diff against `account.dict()` without a `None` `service_title`. `account.enabled` / `account.disabled` when `enable` changed; `account.edited` for the rest |
| `bulk_extend_accounts` (router) | `account.extended` per account, directly before `update_account`, **after** the `ValidationError` `continue`, or a skipped account's entry is saved with the next one |
| `reset_traffic` route | `account.traffic_reset`, in the router before the call: a renewal uses the same function |
| `update_account_user_title` | `account.renamed`, without the name: the customer typed it |
| `replace_account_uuid` | `account.link_replaced`, only when `changed == 1` |
| `create_offer`, `update_offer`, `set_active`, `delete_offer` | `discount.created`, `.edited`, `.resumed` / `.paused`, `.deleted` |
| `save_code` | `discount.code_saved` with the offer's name; add it **again** in the `IntegrityError` path, the rollback removed it |
| `create_campaign` / `cancel_campaign` | `campaign.created` with the number of recipients / `campaign.canceled`, only when `changed > 0`, with that number |
| `update_setting` (auto messages) | `auto_message.edited` |
| `add_notification`, `bulk_send_notification` (router) | `notification.created` before the service call; bulk is one entry with the count. The service is shared with jobs, so it does not record |
| `update_notification`, `remove_notification` | `notification.edited`, `.deleted` |
| `approve_notification`, `decline_notification` | `notification.approved` / `.declined` before `update_status`; result `failed` in the `except` |
| hosts, zones, inbounds, inbound configs | `host.*`, `zone.*`, `inbound.*`, `inbound_config.*`; a copy is `.copied` |
| `delete_all_inbound_clients` | `inbound.clients_deleted` through `record_now(db=db)`, after the server answered; result `failed` when it did not work |
| `login_for_access_token` | `admin.signed_in` through `record_now(actor=Actor("admin", username))`, only on success |
| `restart_server` | `system.restarted` through `record_now(actor=Actor("admin", admin.username))`, before `os.kill`. The route has no `db` |

- [ ] **Step 1: Write the failing tests:** one per table row, with exact actions and the panel user as actor. Also: a bulk extend with one invalid row among three gives two entries; a saved host with a new password has `also_changed: ["password"]` and neither password anywhere in the row; replacing a link leaves neither UUID in the row; sign-in works while the log table is missing; a failed sign-in gives no entry.
- [ ] **Step 2: Run** `python -m unittest tests.test_activity_panel`. Expected: FAIL.
- [ ] **Step 3: Implement.** Empty `NOT_YET`, then delete it and its handling from `test_activity_complete.py`.
- [ ] **Step 4: Run** the suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat: record panel actions`.

---

### Task 8: Customer bot activity

**Files:** Create `src/activity/bot.py`, `tests/test_activity_bot.py`. Modify `src/telegram/__init__.py`, `src/telegram/utils.py`, `src/telegram/user/{user_handlers,discount_handlers,history_handlers}.py`, `src/telegram/topup/handlers.py`.

**Interfaces — produces:**

```python
BUTTONS: Dict[str, Tuple[str, ...]]      # button name -> what its numbers mean, in order
def describe(update, menu: Set[str]) -> Tuple[str, str, dict]   # action, summary, fields for record
def refused(reason: str) -> None         # reason: a class name or a fixed word
def failed(error: Exception) -> None
class BotActivity(BaseMiddleware):       # update_types = ["message", "callback_query"]
    def __init__(self, menu: Set[str], admin_id: int)
```

`BUTTONS`:

| Names | Numbers |
|---|---|
| `my_services`, `buy_or_recharge_service`, `main_menu`, `online_payment`, `buy_service`, `recharge_service`, `history`, `user_info`, `help_links`, `dc:use`, `report_account_usage`, `account_usage_detail`, `report_orders`, `report_transaction` | none |
| `recharge_service_1`, `change_service_name`, `qrcode`, `replace_link`, `replace_link_ok`, `account_detail`, `cancel_reserve`, `dc:renew` | account |
| `buy_service_step_1`, `buy_service_step_2`, `dc:enter`, `dc:remove`, `tu:start`, `tu:buy` | service, account |
| `cancel_reserve_ok` | account, order |
| `tu:cx`, `tu:cy`, `tu:cn` | payment |
| `tu:dest` | bank account |
| `approve_notification`, `decline_notification` | notification |

- [ ] **Step 1: Write the failing tests** on `tests.test_phase1_bot_conversation.BotCase`, with `use_class_middlewares=True` and the middleware set up:
  - `describe`: `replace_link_ok:5:12345678` gives account 5 and `12345678` appears nowhere; `buy_service_step_2:4:0:200000` gives service 4, no account, and not the price; `dc:use:SECRET` and `dc:renew:5:SECRET` do not hold the code; `x:1` gives `unknown`; `qrcode:abc`, `qrcode:` and `qrcode:` + 30 digits give no number.
  - `/start` alone, with an inviter (`details.inviter_id`) and with a code (`details.discount_code: true`, not the code); `/help`; `/my secret` is an `unknown` command; a menu caption; a text is `bot.text` with the text nowhere; a photo is `photo`.
  - Results: a normal tap is `ok`; banned and not in the channel are `refused`; a broken channel check is `failed`; a refused purchase is `refused` with the class name; a crashed purchase, QR code and link replacement are `failed`.
  - The first `/start` of a new customer has that customer's `user_id`. The admin's own chat is recorded as `admin`. The step after "top up" and a bank account is `ENTER_AMOUNT`.
  - A log failure still lets the bot answer, and so does an error in `describe` or `get_step`. A second update on the same thread starts clean: actor and result are not inherited.
  - Every literal prefix in a `callback_query_handler` filter under `src/telegram` (both `call.data` and `c.data`, without `ta:` and the payment bot's `tu:`) is in `BUTTONS`.
- [ ] **Step 2: Run** `python -m unittest tests.test_activity_bot`. Expected: FAIL.
- [ ] **Step 3: Implement `bot.py`.** One context variable holds arrival time, result, reason and the actor token. `pre_process` sets it; `post_process(message, data, exception)` writes with `record_now(..., created_at=arrival)` and always resets both. Both methods catch every exception and log its class name, and the reset is in a `finally`: an error in `pre_process` would otherwise stop the handler from running. Put nothing in `data`: TeleBot passes it to handlers. `failed` wins over `refused`, which wins over `ok`. A number counts only if it is ASCII digits, at most 18 of them, and not 0. The step comes from `src.topup.flow.get_step(db, chat_id, "customer")`.
- [ ] **Step 4: Connect it.** `TeleBot(TELEGRAM_API_TOKEN, use_class_middlewares=True)`, and `bot.setup_middleware(BotActivity(purchase.MENU_CAPTIONS, TELEGRAM_ADMIN_ID))` in `start_bot` after the handlers load. The payment bot is unchanged.
- [ ] **Step 5: Report results.**
  - `place_paid_order`: `refused(class name)` beside `order.refused`; `failed(error)` for any other exception.
  - `IsSubscribedUser`: `refused("banned")` in `refuse_banned`, `refused("not in channel")` where the join message is sent, `failed(error)` in `report_failure`. After the admin alert there, `record_now("bot.check_failed", result="failed", details={"error": class name})`, so it follows the alert's own limit.
  - `failed(error)` in each `except Exception` that ends the customer's request: in `user_handlers.py` the free test, purchase, QR code, replace link (first one), account details and cancel reserve; in `discount_handlers.py` all four; in `history_handlers.py` its one; in `topup/handlers.py` the receipt download. Not `purchase.saved_by_code` and not where only a follow-up message failed: the customer's request itself worked.
- [ ] **Step 6: Run** the suite. Expected: PASS, including `test_phase1_bot_conversation` and `test_log_redaction`.
- [ ] **Step 7: Commit** `feat: record what customers do in the bot`.

---

### Task 9: Panel page and settings tab

**Files:** Create `panel/src/pages/activity/{index,Details,activityFormat}.js`, `panel/src/pages/activity/activity.test.js`, `panel/src/services/activityService.js`, `panel/src/pages/settings/add_edit/ActivityLog.js`. Modify `panel/src/components/httpService/api.js`, `panel/src/routes/index.js`, `panel/src/layout/MenuConfig.js`, `panel/src/pages/settings/index.js`.

**Interfaces — consumes:** the API of Tasks 2 and 3.

```js
// activityFormat.js
export const toQuery = (filters, now) => ({ ... })   // API parameters; empty values left out
export const actorText = (row) => string             // "Customer", "admin", "System (orders)"
```

- [ ] **Step 1: Write the failing tests:** `toQuery` starts 30 days back with no dates; sends no start date when an order, payment or account number is given; keeps dates that were chosen; makes the end date exclusive through `periodParams` of `pages/reports/periodUtils`. The page asks for `kind=event` first; the tabs switch kind; "Load older" appends with `cursor` and disappears when `next` is null; a changed filter starts over and an older answer that arrives late is ignored; a failed load shows an error and a retry button; no rows shows "No activity found"; a row opens its details with old and new values. The settings tab refuses 5 and 4000, accepts 0, and shows a save error.
- [ ] **Step 2: Run** `yarn test --watchAll=false activity` in `panel/`. Expected: FAIL.
- [ ] **Step 3: Implement.** Layout, columns and filters as in the spec's sketch. The shared grid needs a total, so use a plain MUI table, and a stacked list on small screens. Reuse the page header, drawer, date picker, chips and the user picker of the Orders filters. Names and summaries go in `<bdi>`; React's escaping stays on. Rows open by keyboard as well as by mouse. The menu item is `{ title: 'Activity Log', icon: 'history', page: 'activity' }`, first in the last group. The settings tab follows `InviteFriends.js`: labels "Keep bot activity (days)" and "Keep business events (days)", help text "0 keeps them forever. Otherwise 7 to 3650."
- [ ] **Step 4: Run** `yarn test --watchAll=false` and `CI=true yarn build`. Expected: PASS, no warnings.
- [ ] **Step 5: Look at it.** Start the API with `ELORA_CHECK_MODE=1` on an empty development database with made-up rows, and check the page, the drawer and the settings tab at desktop and phone width.
- [ ] **Step 6: Commit** `feat: activity log page and settings`.

---

### Task 10: Stop the Telegram copies, help, final checks

**Files:** Modify `src/notification/{models,schemas,service}.py`, `src/jobs/{notification_jobs,account_jobs}.py`, `src/commerce/service.py`, `src/accounts/router.py`, `src/campaign/service.py`, `src/auto_message/service.py`, `src/telegram/user/{user_handlers,messages}.py`, the six test files that name `send_to_admin`, `tests/test_phase2_notices.py`, `docs/help/manifest.json`. Create `docs/help/{en,fa}/operators/reference/activity-log.md`.

- [ ] **Step 1: Write the failing test** in `tests/test_notification_sending.py`: sending a customer notice calls `send_message_to_admin` zero times. In `tests/test_phase1_bot_conversation.py`: a successful free test sends the admin nothing, a failed one still alerts.
- [ ] **Step 2: Remove** `send_to_admin` from the code, the admin copy in `process_pending_notifications`, `ADMIN_NOTIFICATION`, `_without_subscription_link`, the successful free-test notice and `GET_TEST_SERVICE_ADMIN_ALERT`. Rework tests that only checked the copy; keep what they check about the customer's message. **Keep the column on the model** with a comment that it is unused, or the next autogenerate drops it.
- [ ] **Step 3: Check** `grep -rn send_to_admin src` lists only the model and the old migration, and that these still reach Telegram: top-up card, cancelled top-up, waiting top-ups, card failed, failed order, waiting for capacity, ledger mismatch, channel check, failed free test. Run the suite. Expected: PASS.
- [ ] **Step 4: Write the help** in both languages (reference: fields and columns, actions, rules and limits), with a manifest entry covering `src/activity/` and `panel/src/pages/activity/`. State what still comes to Telegram, both retention settings, that search matches the start of words, and that the log starts empty. Update `operators/how-to/verify-a-top-up` (decisions are in the log), and any other page the check names. Commit, then run `python scripts/check_help.py --base origin/main`. Expected: PASS.
- [ ] **Step 5: Check the speed on PostgreSQL**, in the database of Task 2. Repeat that task's checks, then fill 200,000 made-up rows: `EXPLAIN` uses `ix_activity_log_search` for a rare word and `(kind, created_at, id)` for page 1, page 100 and a cleanup batch; no search takes over 200 ms. Then delete only the database you created.
- [ ] **Step 6: Commit** `feat: customer notices are no longer copied to the admin's Telegram`.
- [ ] **Step 7: Security review** of the whole branch with `backend-design:security-reviewer` (money, sign-in and Telegram handlers changed). Fix what it finds, with a test for each.
- [ ] **Step 8: Run** the suite, black, the panel tests, the panel build and the help check once more. Expected: all PASS.
