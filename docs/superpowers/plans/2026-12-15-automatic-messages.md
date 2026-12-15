# Automatic Discount Messages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The bot sends personal discount codes by itself at three moments (renew early, test to paid, win-back), each set up once by an admin on one panel page.

**Architecture:** New feature folder `src/auto_message/`. `audience.py` finds who matches, `service.py` holds settings, sending, results. Offers, codes, payment and delivery are release 1, unchanged. `renew_early` runs inside the existing expiry reminder job; the other two have their own hourly job.

**Tech Stack:** Python 3.9, FastAPI 0.95, Pydantic v1, SQLAlchemy 2.0, Alembic, pyTelegramBotAPI; React 18, MUI 5, Formik + Yup.

**Spec:** `docs/superpowers/specs/2026-12-15-automatic-messages-design.md`. Read it first. Where this plan is silent, the spec decides.

## Global Constraints

- Python 3.9 and Pydantic v1 only: no `match`, no runtime `X | Y`, use `.dict()`, `class Config`, `orm_mode`. No new dependencies.
- Run Python with `C:/Users/Nader/Desktop/Elora/EloraVPNManager/.venv/Scripts/python.exe` (`$PY` below) from the worktree root. Baseline: 530 backend tests, 117 panel tests.
- `black` files you create. For existing files, only keep black-clean those that already were; never reformat a whole file that wasn't.
- Never edit `.env` files or committed Alembic revisions. Never run `alembic upgrade` without `--sql`; the reviewer runs real migrations on a scratch database.
- `src/auto_message/` must not import `src.telegram` at module level, except that `router.py`/`service.py` may import it inside a function for the test send. `src/discount/` must not import `src.auto_message.service`.
- Database times are naive UTC, with one exception: `renew_early` uses `datetime.now()`, the plain reminder's clock (spec section 5).
- Bot text is Persian, panel text is English. The whole panel page must work at 375 px wide.
- Tests: `unittest`, in-memory SQLite, always `create_all(..., tables=...)`. Test first, see it fail. All functions that depend on time take `now`.
- Commit after each task. End messages with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Do not push or open a PR.
- **Stop for review after Tasks 3, 5 and 6** with a short report: what was built, test counts, anything you decided or doubt.

## Review Focus

1. The offer runs out halfway through a run: no code goes out after that, and those services still get the plain reminder (Task 3).
2. A service is extended by hand after its reminder: the next term still gets a message (Task 2).
3. Renewing deletes the service's notifications: results still count that send, and the same term never sends again (Task 3).
4. The server clock is ahead of UTC: the plain reminder must not go out before `renew_early` (Task 3).
5. Someone forges `dc:renew` data with another customer's account, or garbage: no crash, no access (Task 4).

## File map

| File | Holds |
|---|---|
| `src/auto_message/models.py`, `schemas.py` | `AutoMessage`, `AutoMessageSend`; `AutoMessageKind`, API shapes, validation, default texts |
| `src/auto_message/audience.py` | who matches each kind |
| `src/auto_message/service.py` | settings, status, sending, results, test send |
| `src/auto_message/router.py` | endpoints, wired in `src/__init__.py` |
| `src/jobs/auto_message_jobs.py` | hourly job for `test_to_paid` and `win_back` |
| `src/jobs/notification_jobs.py` | calls `renew_early`, plain reminder skips covered services |
| `src/telegram/user/discount_handlers.py` | `dc:renew` |
| `panel/src/pages/auto_messages/` | page, edit form, format helpers |

---

### Task 1: Tables, migration, release 1 hooks

**Files:** Create `src/auto_message/{__init__,models,schemas}.py`, `src/migration/alembic/versions/<new>_add_auto_messages.py` (down_revision `c5e8a1f3b7d2`), `tests/test_auto_message_models.py`. Modify `src/discount/service.py`.

**Interfaces, produces:**
- `AutoMessageKind(str, Enum)`: `renew_early`, `test_to_paid`, `win_back`.
- `AutoMessage` (`auto_message`): `kind` PK, `enabled` (not null, false), `offer_id` FK `discount_offer.id` nullable with no ondelete, `days`, `repeat_days` nullable, `daily_limit`, `message` String(4096), `modified_by`, `modified_at`.
- `AutoMessageSend` (`auto_message_send`): `id`, `kind`, `user_id` FK SET NULL, `occasion` String(64) not null, `code_id` FK `discount_code.id` not null with no ondelete, `notification_id` FK SET NULL nullable and indexed, `created_at`. Unique `(kind, user_id, occasion)`; index `(kind, created_at)`; index `code_id`.
- `DEFAULTS: Dict[AutoMessageKind, dict]` in `schemas.py`, values from spec sections 6 and 7. The migration holds its own literal copy and inserts the three rows with `enabled=false`.
- `issue_codes(db, offer, user_ids, campaign_id=None)`.
- `delete_offer` refuses when an `AutoMessage.offer_id` or an `AutoMessageSend` (through its code) references the offer. Extend the message: "... is used by an automatic message ...".
- `offer_results`: `codes_sent` and `codes_used_percent` also count a code whose `AutoMessageSend.notification_id` points to a `sent` notification. With no automatic sends, results are exactly as before. `codes_used_percent` keeps its meaning.

- [ ] Tests: one log row per (kind, user, occasion), a second raises `IntegrityError`; deleting a user keeps the row with `user_id` null; `delete_offer` refused when chosen, when sent, allowed otherwise; results count an automatic send, and a campaign send still counts once; `DEFAULTS` messages pass the Task 5 message validator (add this check in Task 5).
- [ ] `$PY -m alembic heads` shows one head; `upgrade c5e8a1f3b7d2:head --sql` and `downgrade head:c5e8a1f3b7d2 --sql` produce valid PostgreSQL. Downgrade drops the enum type too.
- [ ] Check how users and accounts are deleted (`src/users/service.py`, `src/accounts/service.py`) and that the new foreign keys don't block either. Test with SQLite `PRAGMA foreign_keys=ON`, as `tests/test_discount_models.py` does.
- [ ] Commit.

### Task 2: Audiences

**Files:** Create `src/auto_message/audience.py`, `tests/auto_message_db.py` (if builders are needed beyond `DiscountTestCase`), `tests/test_auto_message_audience.py`.

**Interfaces, produces:**
```python
@dataclass(frozen=True)
class Match:
    user_id: int
    occasion: str
    account_id: Optional[int] = None   # renew_early only
    service_name: Optional[str] = None
    days_left: Optional[int] = None    # rounded up, at least 1

def matches(db, setting: AutoMessage, now: datetime) -> List[Match]
```
In sending order: `renew_early` soonest end first, `test_to_paid` latest test end first, `win_back` most recently ended first. Already-sent occasions are excluded here.

Occasions: `"{account_id}:{expired_at:%Y%m%d%H%M%S}"`, `"test"`, `"{last_purchase_order_id}:{n}"` with n = 1..3.

- Reuse `past_purchase()`, `active_account_condition(now)` and the enabled/banned/chat filter. Extract that last filter from `recipients_query` into a shared helper rather than copying it.
- Test accounts are recognised by `config.TEST_ACCOUNT_EMAIL_PREFIX`. `TEST_SERVICE_ID` of 0 gives an empty `test_to_paid`.
- `renew_early`: plain reminder = notification for the account, type `expire_time`, created in the last 14 days. "Not in the last 7 days" = a send whose occasion starts with `"{account_id}:"`; mind that account 1 must not match account 11.
- End dates (`created_at + duration`) are worked out in Python, not with database interval arithmetic, so SQLite and PostgreSQL agree. Load only the needed columns. No query per customer: the number of queries must not grow with the number of customers.

- [ ] Tests, each edge from the spec: `renew_early` exactly at `days` (in) and one second past (out), expired (out), paid order waiting (out), test account (out), two services (two matches), reminder 13 days ago (out) and 15 days ago (in), sent 6 days ago for an older end date (out) and 8 days ago (in), account ids 1 and 11. `test_to_paid`: `days` reached and one second short, 30-day edge, bought before (out), bought with a 100% code (out), has an active account (out), two tests (latest counts), already sent once (out forever), account deleted (in), service id 0. `win_back`: day edge, account deleted (in), `expired_at` later than the order's end (later wins), paid order waiting (out), only a free test (out), repeat edge at `repeat_days`, stops after 3, starts again after a new purchase, order. All three: banned, disabled and no-chat customers out.
- [ ] A query-count test: the same number of queries for 2 and for 20 matching customers, per kind.
- [ ] Commit.

### Task 3: Sending and jobs  → STOP FOR REVIEW

**Files:** Create `src/auto_message/service.py`, `src/jobs/auto_message_jobs.py`, `tests/test_auto_message_sending.py`. Modify `src/jobs/notification_jobs.py`.

**Interfaces, produces:**
- `render(setting, match, first_name, code) -> str`: fill `{discount_code}`, `{days_left}`, `{service_name}`, then `{first_name}` last; escape and cut names (reuse `render_message`, `fill_code`).
- `keyboard_for(match, code) -> list`: one button. `dc:use:<CODE>`, or `dc:renew:<account_id>:<CODE>` when the match has an account. Persian label; reuse release 1's label for the use button.
- `run(db, kind, now=None) -> int`: number queued. Does nothing unless the setting is enabled and `offer_status` is `active`.
- `covered_accounts(db, now) -> Set[int]`: accounts whose **current** end date has a `renew_early` send.
- `run_auto_messages(now=None)`: both hourly kinds; skips outside 10:00-21:59 `Asia/Tehran` (pytz, as in `src/telegram/admin/admin_handlers.py`).

Rules for `run`:
- Remaining = `daily_limit` minus sends of this kind in the last 24 hours. Use UTC for `created_at` whatever `now` is.
- For each match until remaining is 0: re-read the offer and stop the run if it is no longer active; run `check_customer` with an unsaved `DiscountCode(offer_id, user_id)` and skip on `DiscountRefused`; then, in one transaction, insert `AutoMessageSend`, `issue_codes`, `Notification` (type `general`, `approve=True`, `send_to_admin=False`, no `account_id`, no `campaign_id`), commit. Take care that the unsaved code is never added to the session by accident.
- A conflict on the log's unique key rolls that customer back and continues. Any other error is logged, rolled back, and continues.
- An offer with `max_uses`: uses, not codes sent, count against it, as for campaigns.

Jobs: `expire_time_notification_job` calls `run(renew_early, now=datetime.now())` first, then the plain reminder. A failure in the first must not stop the second. `days_to_expire_notification_job` skips `covered_accounts`. The hourly job is registered only if `ENABLE_NOTIFICATION_JOBS`, `max_instances=1`, at minute 0 of every hour; also make the 10:00-21:59 check inside, not only in the trigger.

- [ ] Tests: off, no offer, paused/scheduled/ended/used-up offer sends nothing; limit across several runs and after 24 hours; run twice gives one message; a conflict on one customer leaves the others sent and no orphan code or notification; offer paused mid-run; customer refused by the offer's rules is skipped without using the limit; a customer named `{discount_code}<b>` gets only their own name escaped; plain reminder skipped exactly once for a covered service and sent in every other case in spec section 6; `renew_early` raising still sends the plain reminder; Tehran 09:59, 10:00, 21:59, 22:00; Review Focus 1, 3 and 4.
- [ ] Full backend suite passes. Commit. Report and stop.

### Task 4: Renew button

**Files:** Modify `src/telegram/user/discount_handlers.py`, `src/telegram/user/purchase.py`, `src/telegram/user/discount_messages.py`. Test in `tests/test_discount_bot.py`.

**Interfaces:** callback `dc:renew:<account_id>:<CODE>`. Saves with `purchase.save_code_for` (so the guessing limit applies), then replies with that text and a button `recharge_service_1:<account_id>`. Account missing, not theirs, a test account, or unreadable data: reply with the normal buy button. Use `utils.get_own_account`.

- [ ] Tests: saves and offers renewal for that account; refused code shows the reason and still offers renewal; someone else's account and malformed data (`dc:renew:`, `dc:renew:x:ABC`, `dc:renew:-1:ABC`) give the buy button and no exception; longest callback is at most 64 bytes; `dc:use` behaves as before; the purchase made from that button is a renewal of that account with the discount.
- [ ] Commit.

### Task 5: API  → STOP FOR REVIEW

**Files:** Create `src/auto_message/router.py`, `tests/test_auto_message_router.py`. Modify `src/__init__.py`, `src/auto_message/{schemas,service}.py`.

**Interfaces, produces** (all need `Admin.get_current`):
- `GET /api/auto-messages` → `{"messages": [AutoMessageResponse x3], "jobs_enabled": bool, "has_test_service": bool}` in the order renew, test, win-back. Each: the settings, `offer_name`, `offer_has_customer_rules`, `offer_has_end` , `blocked_reason` (null or a plain English sentence: no offer, offer paused/ended/used up/not started, no test service), `matching` (int), `results` `{last_30_days, all_time}` each `{sent, used, sales, cost}`.
- `PUT /api/auto-messages/{kind}`: body `enabled, offer_id, days, repeat_days, daily_limit, message`. Ranges from spec section 6; `repeat_days` is ignored except for `win_back`. Enabling needs a personal offer that is active or scheduled, and a test service for `test_to_paid`: 400 with a sentence otherwise. Switching **off** or editing text must work even if the offer has since ended. Stores `modified_by`.
- `POST /api/auto-messages/{kind}/test`: body `message`, `offer_id`. Sends to the admin chat with `SAMPLE-CODE` and sample service data, returns `{"ok", "error"}` like `campaigns/test_send`. Reuse `send_test`'s error handling by extracting the Telegram call, not copying it. The sample button must not look usable as a real renewal: `dc:use:SAMPLE-CODE`.

Message validation, shared by PUT and test: `{discount_code}` required; `{service_name}`/`{days_left}` only for `renew_early`; final text fits Telegram's 4096 visible and 4096 raw with the longest values (service name cut to 64 characters); Telegram-HTML rules the same as campaigns. Reuse campaign helpers.

Results: `sent` = delivered notifications; `used`, `sales` (sum `paid`), `cost` (sum `code_discount`) come from `DiscountUse` through the send's code. "Last 30 days" = messages **sent** in the last 30 days and what those codes did. `used` can't exceed `sent` unless a delivery failed after Telegram accepted it; count uses only for delivered sends.

- [ ] Tests: auth on all three; every range edge; unknown kind 422; shared offer refused; switching off with an ended offer works; `matching` equals `len(matches(...))`; results with none, some, and after the customer was deleted; one results query set for all three kinds, not one per send.
- [ ] Full backend suite passes. Commit. Report and stop.

### Task 6: Panel page  → STOP FOR REVIEW

**Files:** Create `panel/src/pages/auto_messages/{index,EditDialog,autoMessageFormat,autoMessageFormat.test}.js`, `panel/src/services/autoMessageService.js`. Modify `panel/src/routes/index.js`, `panel/src/layout/MenuConfig.js`, `panel/src/components/httpService/api.js`.

- Layout, wording and warnings: spec section 9. Route `auto-messages`, menu title "Automatic Messages" after "Discount Codes".
- Reuse `Editor` and `Preview` from `pages/campaigns/new` (hide the photo field through an optional prop whose default keeps campaigns unchanged), `visibleLength`, `errorDetail`, `separateNum`, the offer list from `discounts/usable` filtered to personal. If the chosen offer is no longer usable, show it by name as unavailable, don't blank it silently.
- Switching on opens a confirmation with the matching count and daily limit, and the note about the offer's own rules when it has any. Switching off needs no confirmation.
- With no personal offer, the edit dialog links to creating one.
- Loading, error with retry, and disabled-while-saving states. Switches and buttons have accessible names that include the message name.
- Amounts use the panel's existing grouped format. Percentages: 0 sent shows "0", not "NaN%".

- [ ] Jest tests for `autoMessageFormat`: summary sentence per kind, results line with 0 sent, confirmation text (singular/plural, limit above and below the count), message problems per kind, length.
- [ ] Panel tests: Jest finds nothing inside a `.claude` path. Run from a scratch copy of `panel/` (without `node_modules`) with a directory junction to the real `node_modules`; remove the junction with `(Get-Item <path>).Delete()`.
- [ ] `CI=true yarn build` passes with no warnings. Remove build output from the worktree unless it is ignored by git. Commit. Report and stop.

## After the last task (reviewer)

Real migrations on a scratch PostgreSQL (up, down, up), two runs at the same moment on PostgreSQL, security review, end-to-end check in the browser, then ask the owner about pushing.
