# Admin Accounts, Roles and Preferences Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Several admins, each with their own login, role, Telegram link and preferences, managed in the panel instead of `.env`.

**Architecture:** Admins live in a new `admin` table. Each request loads the admin named by the token, so roles and disabling work at once. `src/admins/directory.py` is the only place that says which Telegram accounts are admins; `src/topup` receives it as injected functions. The panel loads `GET /admin/me` before it shows any page.

**Tech Stack:** Python 3.9, FastAPI 0.125, Pydantic v1, SQLAlchemy 2.0, Alembic, PostgreSQL 17, pyTelegramBotAPI 4.12, React 18 (CRA), MUI 5, Formik, Redux, dayjs, moment-jalaali.

**Spec:** `docs/superpowers/specs/2026-12-25-admin-accounts-design.md`. Read it with this plan: tables, roles and texts are defined there and not repeated here.

## Global Constraints

- Python 3.9: no `match`, no runtime `X | Y`. Pydantic v1: `.dict()`, `class Config`, `orm_mode`.
- One new Alembic revision, on top of `b7d2f4a9c6e1`. Never edit a committed revision or a `.env` file.
- No new packages, in Python or in the panel.
- Tests use in-memory SQLite and only the needed tables. Never call `create_all()` without `tables=`.
- Never log or store a password, hash, link code, bot token or setting value.
- The panel stays English and left-to-right. Bot texts are Persian.
- Black formats `src tests main.py`. `CI=true yarn build` treats lint warnings as errors.
- Every commit ends with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`. Commit by path. Do not push.
- Never run the bots or jobs against live data. Use `ELORA_CHECK_MODE=1`.
- `TestClient` cannot be used: it needs `httpx`, which this repository does not install. HTTP tests use `call()` from `tests/admin_db.py` (Task 1).
- Python commands below need a fresh Python 3.9 environment with `requirements.txt` installed. The `venv` in the main checkout is old (FastAPI 0.95.2). Panel commands run in `panel/`, after `yarn install --frozen-lockfile`.

## Review Focus

1. A password in Persian letters or over 72 bytes, or a username or password with a NUL character, is typed at sign-in: the answer is 401, never a server error. (Tasks 2 and 3)
2. An admin is disabled while the bot waits for their typed amount, reason or bonus value: the typed text changes nothing. (Task 7)
3. Telegram is slow or down when an admin is linked, unlinked or disabled: the change is kept and the panel answers without waiting. (Task 9)
4. A panel tab from before the upgrade saves the Telegram settings with `TELEGRAM_ADMIN_ID`: a clear 400, and none of the values is half saved. (Task 5)
5. An admin's zone has no midnight on a clock-change day: the picked day is still the day shown. (Task 14)

## Decisions this plan adds

- The table's model is `AdminAccount`. `Admin` stays the name of the dependency class that all routers import.
- An attempt is counted before the password is checked and removed when it is right. Otherwise parallel tries slip past the limit.
- The app's exception handler drops response headers today. `Retry-After` needs them, so it passes `exc.headers` on.
- Resetting or changing a password, and disabling, also cancel that admin's open link codes. A stolen session must not leave one behind.
- Unknown usernames are not written to the activity log as typed: people type passwords there by mistake.
- `src/admins/*` imports `src.telegram` only inside functions: `src.telegram` imports the app.
- `src/telegram/topup/handlers.py` is never imported by other modules. Startup loads it by file path, so an import would register every handler twice.

## Files

| Path | Responsibility |
|---|---|
| `src/admins/models.py` | `AdminAccount`, `AdminLinkCode`, `AdminAuditLog` |
| `src/admins/schemas.py` | `Admin` dependency, request and response schemas |
| `src/admins/passwords.py` | Hash, check, rules, temporary passwords |
| `src/admins/throttle.py` | Counters in memory |
| `src/admins/audit.py` | `record()` and the activity query |
| `src/admins/service.py` | Sign-in, profile, managing admins, last-owner rule |
| `src/admins/first_owner.py` | First owner at startup |
| `src/admins/reset_owner.py` | Recovery command |
| `src/admins/link.py` | Link codes: create, redeem, unlink |
| `src/admins/directory.py` | Telegram ID to admin; who gets which alert |
| `src/admins/router.py` | All routes of the spec's API table |
| `src/topup/access.py` | `AdminAccess`: the functions `src/topup` receives |
| `src/telegram/admin/link_handlers.py` | `/start link_<code>` |
| `src/telegram/admin/link_notice.py` | Messages after a link change |
| `src/telegram/topup/command_menu.py` | Command menus of the payment bot |
| `tests/admin_db.py` | Shared engine, `make_admin()`, `call()`, `fixed_access()` |
| `panel/src/utils/preferences.js` | Active zone, calendar, rows; readable outside React |
| `panel/src/utils/moments.js`, `tehranDays.js` | Moments in the admin's zone; days in Tehran |
| `panel/src/layout/AdminGate.js` | Loads the admin, forced password change |
| `panel/src/pages/profile/`, `panel/src/pages/admins/` | The new pages |

---

## Stage 1: Accounts, signing in, roles

### Task 1: Tables

**Files:**
- Modify: `src/admins/models.py` (replace; today it holds only unused imports), `src/commerce/models.py`, `src/topup/audit.py`
- Create: `src/migration/alembic/versions/<id>_add_admin_accounts.py`, `tests/admin_db.py`
- Test: `tests/test_admin_models.py`

**Interfaces:**
- Produces: `AdminAccount`, `AdminLinkCode`, `AdminAuditLog` with the spec's columns; `AdminRole(str, Enum)` with `owner`, `admin`, stored as a plain string column with a check constraint; `Payment.reviewed_by`, `BonusAuditLog.admin_username`.
- Produces: `tests.admin_db.ADMIN_TABLES`, `make_session(*extra_tables) -> Session`, `make_admin(db, username="boss", role="owner", password="correct horse 1", **columns) -> AdminAccount`. The engine uses `StaticPool` and `check_same_thread=False`, because sync routes run in other threads.
- Produces: `call(method, path, *, token=None, body=None, form=None, address="1.1.1.1") -> Answer` with `status`, `headers`, `text`, `json()`. It awaits the ASGI app once with `asyncio.run`, a hand-made `scope` (`client=(address, 1)`) and no `lifespan`, so no job or bot starts. Background tasks run before it returns. Tests replace the database with `app.dependency_overrides[get_db]` and remove that in `tearDown`.

- [ ] **Step 1: Write the failing tests**

```python
def test_username_is_unique_without_regard_to_case(self):
    make_admin(self.db, "Sara")
    with self.assertRaises(IntegrityError):
        make_admin(self.db, "sara")

def test_telegram_id_must_be_positive_and_unique(self):
    for bad in (0, -5):
        with self.assertRaises(IntegrityError):
            make_admin(self.db, f"a{abs(bad)}", telegram_id=bad)
        self.db.rollback()
    make_admin(self.db, "one", telegram_id=7)
    with self.assertRaises(IntegrityError):
        make_admin(self.db, "two", telegram_id=7)

def test_defaults(self):
    row = make_admin(self.db)
    self.assertEqual(
        (row.time_zone, row.date_format, row.language, row.start_page, row.rows_per_page),
        ("Asia/Tehran", "jalali", "fa", "dashboard", 10),
    )
    self.assertEqual((row.enable, row.must_change_password, row.session_version), (True, False, 1))
    self.assertTrue(row.alert_receipts and row.alert_messages and row.alert_system)
```

- [ ] **Step 2: Run** `python -m unittest tests.test_admin_models`. Expected: import error.
- [ ] **Step 3: Write the models.** Unique indexes `ux_admin_username_lower` on `func.lower(username)`, `ux_admin_email_lower` on `func.lower(email_address)`. Check constraints on `role`, `telegram_id > 0`, `date_format`, `language`. Index `admin_audit_log (actor_id, action, created_at)` and `(created_at)`, and `admin_link_code (code_hash)` unique. `details` is `sa.JSON`, which SQLite can create too. Not-null columns also get a `server_default`. `username` is `String(128)` in the table, because the first owner's name is copied as it is; the 3 to 64 rule belongs to the create request.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Write the revision** with the steps in `.claude/skills/create-migration/SKILL.md`, against the development database. Then `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head`. Expected: all succeed, and `python -m unittest tests.test_migration_heads` passes.
- [ ] **Step 6: Commit** `feat(admins): tables for admin accounts, link codes and activity`

### Task 2: Passwords and throttling

**Files:**
- Create: `src/admins/passwords.py`, `src/admins/throttle.py`
- Test: `tests/test_admin_passwords.py`, `tests/test_admin_throttle.py`

**Interfaces:**
- Produces: `hash_password(password: str) -> str`; `check_password(password: str, hashed: Optional[str]) -> bool`; `password_problem(password: str, username: str) -> Optional[str]`; `temporary_password() -> str` (`secrets.token_urlsafe(15)`, 20 characters).
- Produces: `class Throttle(clock=time.monotonic, max_entries=10_000)` with `begin(username, address, *, limit_username: bool = True) -> Attempt` and `succeed(username, address) -> None`; `Attempt(NamedTuple)`: `wait: int` (0 = go on), `report: bool`; module instance `throttle`.

- [ ] **Step 1: Write the failing tests**

```python
def test_sign_in_input_never_raises(self):
    hashed = hash_password("correct horse 1")
    for typed in ("رمز" * 40, "x" * 73, "a\0b", ""):
        self.assertFalse(check_password(typed, hashed))
        self.assertFalse(check_password(typed, None))

def test_rules(self):
    self.assertIsNone(password_problem("رمزعبورمن", "sara"))  # 9 letters, 18 bytes
    for bad in ("short", "x" * 73, "a\0" * 8, "sara.karimi.1", "password1234"):
        self.assertIsNotNone(password_problem(bad, "Sara.Karimi.1"), bad)
```

The throttle tests use `self.now` as the clock:

```python
def fail(self, times, username="sara", address="1.1.1.1", **kw):
    return [self.throttle.begin(username, address, **kw).wait for _ in range(times)]

def test_five_tries_then_30_seconds_then_double(self):
    self.assertEqual(self.fail(6), [0, 0, 0, 0, 0, 30])
    for wait in (60, 120, 240, 480, 900, 900):
        self.now += 900
        self.assertEqual(self.fail(2), [0, wait])

def test_success_clears_the_pair(self):
    self.fail(4)
    self.throttle.succeed("SARA", "1.1.1.1")
    self.assertEqual(self.fail(5), [0] * 5)

def test_forged_addresses_hit_the_username_limit(self):
    waits = [self.throttle.begin("sara", f"10.0.0.{i}").wait for i in range(51)]
    self.assertEqual(waits[:50], [0] * 50)
    self.assertGreater(waits[50], 0)
    self.assertEqual(
        self.throttle.begin("sara", "9.9.9.9", limit_username=False).wait, 0
    )

def test_report_once_per_username_in_15_minutes(self):
    reports = [self.throttle.begin("sara", "1.1.1.1").report for _ in range(9)]
    self.assertEqual(reports.count(True), 1)

def test_memory_is_bounded(self):
    small = Throttle(clock=lambda: self.now, max_entries=100)
    for i in range(1000):
        small.begin(f"u{i}", "1.1.1.1")
    self.assertLessEqual(small.size(), 200)  # 100 pairs and 100 usernames
```

- [ ] **Step 2: Run both.** Expected: import errors.
- [ ] **Step 3: Implement `passwords.py`.** Reuse `pwd_context` and move it here. `check_password` runs `pwd_context.dummy_verify()` when there is no hash, or when the typed text is over 72 bytes or contains a NUL, then returns False. The common list is a `frozenset` of about 100 entries of 12 or more characters, compared in lower case; shorter ones are refused by length already.
- [ ] **Step 4: Implement `throttle.py`:** a lock, two `OrderedDict`s that drop their oldest entry. The pair key is `(username.lower()[:128], address)`. The fifth counted try sets `blocked_until = now + min(30 * 2 ** (count - 5), 900)`. A refused try does not count. A pair is forgotten one hour after its last try. The username counter keeps the times of the last 900 seconds and refuses at 50; `succeed` removes the newest one. With `limit_username=False` the try still counts there, but is not refused.
- [ ] **Step 5: Run both.** Expected: PASS.
- [ ] **Step 6: Commit** `feat(admins): password rules and sign-in throttling`

### Task 3: Signing in from the database, first owner

**Files:**
- Create: `src/admins/audit.py`, `src/admins/service.py`, `src/admins/first_owner.py`
- Modify: `src/admins/schemas.py`, `src/admins/router.py`, `src/utils/jwt.py`, `src/__init__.py`, `deploy/tests/smoke.sh`
- Test: rewrite `tests/test_jwt.py`, change `tests/test_auth_hardening.py` (keep `build_sudoers` and the init-data tests), create `tests/test_admin_sign_in.py`, `tests/test_first_owner.py`

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces: `create_admin_token(admin_id: int, session_version: int) -> str`; `get_admin_payload(token) -> Optional[dict]` with `id`, `version`.
- Produces: `Admin(BaseModel)`: `id: int = 0`, `username: str`, `role: AdminRole = AdminRole.admin`, `telegram_id: Optional[int] = None`, `must_change_password: bool = False`. The defaults keep `Admin(username="boss")` in existing tests working with the fewest rights. `is_sudo` goes away.
- Produces: three dependencies with the signature `(cls, db, token) -> Admin`: `get_signed_in` (token, enabled, version), `get_current` (also 403 `password_change_required`), `get_owner` (also 403 `Only owners can do this`). The later ones call the earlier ones directly.
- Produces: `audit.record(db, action: str, *, actor_id=None, target_id=None, details=None, ip=None) -> None`, which adds a row and does not commit; `target_id` is always an admin's id, and ids of orders and payment accounts go into `details`; `client_address(request) -> str`; `service.sign_in(db, username, password, address) -> str` (a token), raising `HTTPException`; `service.confirm_password(db, admin_id, password, address) -> AdminAccount`.
- Produces: `first_owner.ensure(db) -> None`.
- Action names, used from here on: `sign_in`, `sign_in_throttled`, `admin_created`, `admin_edited`, `role_changed`, `admin_enabled`, `admin_disabled`, `password_changed`, `password_reset`, `signed_out_everywhere`, `telegram_linked`, `telegram_unlinked`, `settings_changed`, `payment_account_created`, `payment_account_edited`, `payment_account_deleted`, `order_edited`, `first_owner_created`, `owner_recovered`.

- [ ] **Step 1: Write the failing tests.** `tests/test_jwt.py`: the leaked-key test stays, with a real admin row. New cases, each expecting 401: a token without a version, a token of the old form (`sub` = username, `access` = `sudo`), a subscription token, an unknown id, a disabled admin, `session_version` raised by one. And:

```python
def test_role_comes_from_the_database(self):
    row = make_admin(self.db, "sara", role="owner")
    token = create_admin_token(row.id, 1)
    self.assertEqual(Admin.get_owner(db=self.db, token=token).username, "sara")
    row.role = "admin"
    self.db.commit()
    self.assertStatus(403, Admin.get_owner, token)

def test_temporary_password_opens_only_the_password_change(self):
    row = make_admin(self.db, "sara", must_change_password=True)
    token = create_admin_token(row.id, 1)
    self.assertTrue(Admin.get_signed_in(db=self.db, token=token).must_change_password)
    self.assertStatus(403, Admin.get_current, token, "password_change_required")
```

`tests/test_admin_sign_in.py`, through `call()` with a fresh `Throttle`. `sign_in(username, password, address="1.1.1.1")` posts the form:

```python
def test_same_answer_for_unknown_wrong_and_disabled(self):
    answers = [self.sign_in(u, "wrong password") for u in ("sara", "nobody", "off")]
    self.assertEqual({(a.status, a.text) for a in answers}, {(401, answers[0].text)})

def test_throttled_answer_has_retry_after(self):
    for _ in range(5):
        self.sign_in("nobody", "wrong password")
    answer = self.sign_in("nobody", "wrong password")
    self.assertEqual((answer.status, answer.headers["retry-after"]), (429, "30"))

def test_attacked_owner_can_sign_in_from_a_known_address(self):
    self.sign_in_ok("sara", address="5.5.5.5")
    for i in range(60):
        self.sign_in("sara", "wrong password", address=f"10.0.0.{i}")
    self.assertEqual(self.sign_in_ok("sara", address="5.5.5.5").status, 200)
    self.assertEqual(self.sign_in("sara", PASSWORD, address="6.6.6.6").status, 429)
```

Also: the usernames `a\0b` and `"x" * 129` get the same 401 without a query (PostgreSQL refuses NUL in a text, SQLite does not, so assert that `db.query` and `db.execute` are not called); a known address older than 30 days does not count; an attacked admin with `must_change_password` signs in from a new address; the username is matched without regard to case; `last_login_at` is set; no audit row contains the typed name of an unknown user.

`tests/test_first_owner.py`: created from `SUDOERS` with `TELEGRAM_ADMIN_ID` copied; an ID of 0 becomes null; a username with a space is kept; nothing created when the table has any admin, when `SUDOERS` is empty, or when the password is over 72 bytes (`assertLogs`); a second call, and a call that meets `IntegrityError`, leave one row; a changed password makes the `.env` password fail. Last, the order at startup:

```python
def test_first_owner_comes_before_the_bots(self):
    names = [f.__name__ for f in app.router.on_startup]
    self.assertEqual(names[0], "create_first_owner")
```

- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement tokens and dependencies.** Claims: `sub` = the id as text, `ver`, `access` = `panel`, and `exp` as today. `ver` must be an `int`. Raise `session_version` in SQL (`AdminAccount.session_version + 1`), never from a value read earlier.
- [ ] **Step 4: Implement `sign_in`.** Order: load the row by `func.lower(username)`, treating a name with NUL or over 128 characters as unknown; decide `limit_username` (false for a temporary password, or a `sign_in` row of that admin and address in the last 30 days); `throttle.begin`, and when it says `report`, record `sign_in_throttled` and commit; check the password (with `None` for no row); refuse a disabled admin with the same 401; `throttle.succeed`; set `last_login_at`; `record`; commit. The 429 text is `Too many tries. Try again in {wait} seconds.` `confirm_password` uses `limit_username=False` and answers 400 `Your current password is wrong`.
- [ ] **Step 5: Implement the first owner.** In `src/__init__.py`, register `create_first_owner` right after `app = FastAPI(...)`, above the import of `src.campaign.router`: that import loads `src.telegram`, whose own startup hook starts the bot. It does not look at `CHECK_MODE`. When admins exist and `SUDO_PASSWORD` is set, log that both lines can be removed. Pass `headers=getattr(exc, "headers", None)` in both JSON answers of the exception handler.
- [ ] **Step 6: Extend `deploy/tests/smoke.sh`:** after the `.env` check, signing in as `admin` with `p$a'ss word` answers 200.
- [ ] **Step 7: Run all backend tests.** Expected: PASS.
- [ ] **Step 8: Commit** `feat(admins): sign in from the database and create the first owner`

### Task 4: Profile and admin management API

**Files:**
- Modify: `src/admins/schemas.py`, `src/admins/service.py`, `src/admins/router.py`, `src/admins/audit.py`, `.github/workflows/ci.yml`
- Test: `tests/test_admin_api.py`, `tests/test_admin_last_owner_pg.py`

**Interfaces:**
- Consumes: Task 3.
- Produces the routes of the spec's API table, except the four `telegram-link` ones (Task 9). Shapes:
  - `MeResponse`: every column of `admin` except `hashed_password` and `session_version`.
  - `AdminResponse`: id, username, role, enable, must_change_password, full_name, email_address, phone_number, telegram_id, telegram_username, last_login_at, created_at.
  - `POST /admin/me/password` takes `current_password`, `new_password`, returns `Token`.
  - `POST /admins/` takes username, role, full_name, email_address, phone_number, `current_password`; returns `{"admin": AdminResponse, "temporary_password": str}`. Reset returns the same.
  - `PUT /admins/{id}` changes only the fields sent; `current_password` is needed only when the role changes.
  - `GET /admins/` returns `{"admins": [...], "total": n}`. `GET /admins/activity?offset&limit&admin_id` returns `{"activity": [...], "total": n}`, newest first, limit 20 by default and 100 at most, with `actor` and `target` as usernames. `admin_id` matches either one.
- Produces: `service.cancel_codes(db, admin_id: int) -> None`, which marks an admin's unused link codes as used and does not commit. Password change, reset and disable call it; so do Tasks 6 and 9.
- Produces: `START_PAGES` in `schemas.py`: `dashboard users accounts orders payments transactions reports services discounts notifications campaigns auto-messages zones hosts inbounds inbounds/configs admins settings help`.

- [ ] **Step 1: Write the failing tests**
  - `PUT /admin/me` with `role`, `enable` or `username`: 422, row unchanged.
  - `time_zone` `Mars/Base`, `rows_per_page` 25, `start_page` `nowhere`: 422. Rows allowed: 10, 20, 30.
  - Password change: wrong current password 400; the old token then answers 401 and the returned one 200; `must_change_password` is cleared; the new password equal to the current one is refused.
  - Sign out everywhere: both tokens of that admin answer 401.
  - Create: the temporary password signs in; the row has `must_change_password`. `sara` when `Sara` exists: 409. A duplicate email in other case: 409. An empty email is stored as null, twice.
  - Disabling ends that admin's session at once. Enabling again does not bring the old session back.
  - One's own role, `enable` and reset through `/admins/{id}`: 409.
  - The last enabled owner: 409 `At least one enabled owner is needed`.
  - An admin gets 403 on every `/admins` route.
  - The text of every answer in this file contains neither `$2b$` nor `hashed`.
  - An unused link code is cancelled by password change, reset and disable.
  - Each change writes its action with old and new values, and no row's details contain a password used in the test.

- [ ] **Step 2: Write the PostgreSQL test.** Skipped unless `TEST_POSTGRES_URL` is set. Two enabled owners, two threads with a `Barrier`, each making the other an admin. Assert exactly one enabled owner is left and exactly one call was refused.
- [ ] **Step 3: Run.** Expected: FAIL; the PostgreSQL test is skipped.
- [ ] **Step 4: Implement.** Request schemas use `extra = "forbid"`. Declare `/admins/activity` above `/admins/{id}`. For a change that removes an enabled owner: select all enabled owners `ORDER BY id` with `.with_for_update()` and `.populate_existing()`, then count those other than the target. `IntegrityError` becomes 409, naming the field by its index.
- [ ] **Step 5: Add to the CI job `migrations`,** after "Migrate an empty database": `TEST_POSTGRES_URL="$SERVER/fresh" python -m unittest tests.test_admin_last_owner_pg`. Run it locally against a throwaway PostgreSQL. Expected: PASS, not skipped.
- [ ] **Step 6: Run all backend tests.** Expected: PASS.
- [ ] **Step 7: Commit** `feat(admins): profile and admin management API`

### Task 5: Owner-only routes and naming who changed what

**Files:**
- Modify: the routers of `hosts`, `inbounds`, `inbound_configs`, `middleware`, `config_setting`, `referral`, `commerce`, `campaign`; `src/__init__.py`
- Test: `tests/test_route_access.py`, `tests/test_admin_audit.py`, and existing tests that call these routes

**Interfaces:**
- Consumes: `Admin.get_owner`, `audit.record`.
- Produces: `GET /campaigns/invite/text` (any admin) with `invite_message`, `button_label`, `share_text`. The invite campaign page needs only these from `/referral/settings`. The auto-message page reads no settings.

- [ ] **Step 1: Write the failing inventory test.** Walk `app.routes`. For each `APIRoute` and method, collect the dependency calls recursively, as `calls()` in `tests/test_discount_router.py` does. Compare with three literal sets in the test: `PUBLIC`, `ANY_ADMIN`, `OWNER`.

```python
def test_every_route_is_classified(self):
    self.assertEqual(set(self.found), PUBLIC | ANY_ADMIN | OWNER)
    self.assertFalse(PUBLIC & ANY_ADMIN or PUBLIC & OWNER or ANY_ADMIN & OWNER)

def test_routes_use_the_dependency_of_their_list(self):
    for route, calls in self.found.items():
        expected = "public" if route in PUBLIC else "owner" if route in OWNER else "admin"
        self.assertEqual(kind(calls), expected, route)
```

`GET /admin/me` and `POST /admin/me/password` use `get_signed_in`, which counts as `admin`. Fill the sets from the spec's role table, not from the code. `PUBLIC` is exactly: `POST /api/admin/token`, `GET /api/sub/{uuid}`, `GET /api/version`, `GET /api/health`, `POST /api/club/profile`, `GET /static/config.json`, `GET /`. If the walk finds another route without a login, stop and report it.

- [ ] **Step 2: Write the other failing tests.** Every route in `OWNER` answers 403 to an admin's token through `call()`. No `ANY_ADMIN` route has a response model that contains `HostResponse`, checked recursively. `TELEGRAM_ADMIN_ID` is refused with 400 by POST, PUT, bulk and DELETE; a bulk save that contains it saves none of its values; `GET /settings` leaves it out, because the settings tabs post back what they were given. In `test_admin_audit.py`: settings rows hold key names only; payment account create, edit and delete hold old and new `card_number` and `account_number`, and `payment_account_id` except on create, which has no id yet; an order edit holds `order_id` and the changed fields with old and new values, and its `target_id` is null; a refused edit writes no row.
- [ ] **Step 3: Run.** Expected: FAIL.
- [ ] **Step 4: Implement.** Swap the dependency on the owner-only routes: zone POST, PUT, DELETE; payment-account POST, PUT, DELETE; everything in the other listed areas. The 400 text is `The admin's Telegram account is now set in My profile`. Call `audit.record` before the service call: the services commit the same session, so the change and its row are saved together. Read old values before the change.
- [ ] **Step 5: Run all backend tests.** Expected: PASS.
- [ ] **Step 6: Commit** `feat(admins): owner-only routes and an activity record of money changes`

### Task 6: Recovery command

**Files:**
- Create: `src/admins/reset_owner.py`
- Modify: `deploy/elora`, `deploy/tests/server_test.sh`
- Test: `tests/test_reset_owner.py`

**Interfaces:**
- Produces: `reset_owner(db, username: str) -> str` (the temporary password); `python -m src.admins.reset_owner <username>`; `elora reset-owner <username>`.

- [ ] **Step 1: Write the failing tests.** An existing disabled admin becomes an enabled owner with a temporary password, no Telegram link, a higher `session_version` and no open link code. An unknown name creates an owner. With an empty table `TELEGRAM_ADMIN_ID` is copied; otherwise not. A new name must meet the username rule; an existing one need not. One `owner_recovered` row with a null actor and no password. The last test starts a subprocess with a temporary SQLite file and invented tokens for both bots, so that both `TeleBot` objects really exist. It replaces these with functions that write `CALLED` to stderr and raise, then runs the real command with `runpy.run_module("src.admins.reset_owner", run_name="__main__")`: `telebot.apihelper._make_request`, `TeleBot.infinity_polling`, `TeleBot.polling`, `uvicorn.run`, `BackgroundScheduler.start`. Assert exit code 0, the username and password on stdout, and no `CALLED`. Do not count threads: building a `TeleBot` starts two worker threads, which do nothing alone. The process must still end by itself, within a timeout of 60 seconds.

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Importing `src` builds the app but starts nothing: jobs and bots start only in startup hooks, and the test keeps it that way. Print only the username, the password and one line saying it must be changed at sign-in. A wrong number of arguments exits with 2.
- [ ] **Step 4: Add `cmd_reset_owner` to `deploy/elora`:** exactly one argument, `need_installation`, `lock`, then `compose run --rm -T elora python -m src.admins.reset_owner "$1"` with stdin from `/dev/null`. This works while Elora is stopped. Add it to `usage` and to the command list in `main`.
- [ ] **Step 5: Extend `server_test.sh`:** after the restore tests, `reset-owner admin` prints a password that signs in with 200, and the `.env` password then answers 401. Read the later steps first: any that sign in must use the new password.
- [ ] **Step 6: Run** the unit test, and `shellcheck deploy/elora deploy/tests/*.sh`. Run `server_test.sh` on a throwaway Linux machine or WSL, or report it as not run. Expected: PASS.
- [ ] **Step 7: Commit** `feat(admins): recover an owner from the server`

---

## Stage 2: Telegram

### Task 7: Who is an admin, and who decided

**Files:**
- Create: `src/admins/directory.py`, `src/topup/access.py`
- Modify: `src/topup/{admin,accounts,service,config}.py`, `src/telegram/topup/handlers.py`, `src/telegram/admin/admin_handlers.py`, `src/commerce/{service,schemas}.py`
- Test: `tests/test_admin_directory.py`, `tests/test_topup_reviewer.py`; adapt `test_phase1_panel_topups`, `test_phase2_topup`, `test_phase4b_pdf`, `test_topup_accounts`, `test_topup_fixes`, `test_topup_handlers`

**Interfaces:**
- Produces in `directory.py`, each opening its own `GetDB()`: `is_admin(telegram_id) -> bool`, `is_owner(telegram_id) -> bool`, `username_of(telegram_id) -> Optional[str]`, `recipients(kind: AlertKind) -> List[int]`; `AlertKind(str, Enum)`: `receipts`, `messages`, `system`; `record_by_telegram(db, telegram_id, action, details) -> None`.
- Produces: `AdminAccess(NamedTuple)` in `src/topup/access.py`: `is_admin`, `is_owner`, `username_of`, `receipt_recipients: Callable[[], List[int]]`, `record`.
- Changes: `TopupAdmin(session_factory, access, customer, admin)` and `AccountAdmin(session_factory, access, admin)`. `approve_topup`, `adjust_and_approve` and `reject_topup` get `reviewed_by: Optional[str] = None`. `set_bonus_rule` gets `admin_username: Optional[str] = None`.
- Produces: `tests.admin_db.fixed_access(admins, owners=None, names=None) -> AdminAccess`; owners default to the admins.

- [ ] **Step 1: Write the failing directory tests**

```python
def test_nobody_matches_zero_or_nothing(self):
    make_admin(self.db, "sara")  # not linked
    for value in (0, None, -1):
        self.assertFalse(directory.is_admin(value))

def test_env_admin_counts_only_while_the_table_is_empty(self):
    with patch.object(config, "TELEGRAM_ADMIN_ID", 77):
        self.assertTrue(directory.is_owner(77))
        self.assertEqual(directory.recipients(AlertKind.receipts), [77])
        make_admin(self.db, "off", enable=False)
        self.assertFalse(directory.is_admin(77))
        self.assertEqual(directory.recipients(AlertKind.receipts), [])

def test_owners_get_receipts_and_system_alerts_nobody_wants(self):
    make_admin(self.db, "boss", telegram_id=1, alert_receipts=False,
               alert_messages=False, alert_system=False)
    self.assertEqual(directory.recipients(AlertKind.receipts), [1])
    self.assertEqual(directory.recipients(AlertKind.system), [1])
    self.assertEqual(directory.recipients(AlertKind.messages), [])
```

Also: disabling takes effect in the next call.

- [ ] **Step 2: Write the failing top-up tests.** Approve, adjust and reject in the bot store `reviewed_by`, and approve sets `created_by`; `reviewed_by_admin_id` stays the Telegram ID. The same from the panel, with the panel username and a null ID. A customer's cancel leaves `reviewed_by` null. An old transaction still shows `Telegram <id>`. An admin who is not an owner can open the account screens, without edit buttons, and is refused for `ta:thr`, `ta:pct`, `ta:del`, `ta:st` sent by hand. After `is_admin` turns false between the question and the typed answer, `handle_adjust_input`, `handle_reject_input` and `handle_edit_input` change nothing. The same for `handle_edit_input` when only `is_owner` turns false. Switching an account on or off records `payment_account_edited`.
- [ ] **Step 3: Run.** Expected: FAIL.
- [ ] **Step 4: Implement.** `handle_edit_input` checks `state.payload["admin_id"]` with `is_owner` before it saves. `post_card` loops over `access.receipt_recipients()` and wraps each admin's sends in their own `try`; it raises only when no admin got the card, so the "card failed" alert still works. `IsAdminUser.check` returns `directory.is_admin(message.from_user.id)`. Remove `ADMIN_IDS`; the customer-cancelled message goes to `recipients(AlertKind.receipts)`. Read `config.TELEGRAM_ADMIN_ID` when called, not at import. Add `reviewed_by` to `PaymentResponse`.
- [ ] **Step 5: Run all backend tests.** Expected: PASS.
- [ ] **Step 6: Commit** `feat(bot): admins come from the database, and decisions name them`

### Task 8: Alerts to every admin who wants them

**Files:**
- Modify: `src/telegram/utils.py`, `src/jobs/{topup_jobs,ledger_jobs,notification_jobs,order_jobs}.py`, `src/telegram/user/user_handlers.py`, `src/telegram/topup/handlers.py`, `src/campaign/{service,router}.py`, `src/auto_message/{service,router}.py`
- Test: `tests/test_admin_alerts.py`; adapt the tests that patch `TELEGRAM_ADMIN_ID` (`test_campaign_*`, `test_notification_sending`, `test_phase1_bot_conversation`)

**Interfaces:**
- Consumes: `directory.recipients`, `AlertKind`.
- Changes: `send_message_to_admin(message, parse_mode="html", keyboard=None, disable_notification=False, kind=AlertKind.system)`; `deliver_to_admin(chat_id: Optional[int], text, markup, photo_url=None)`; campaign `send_test(content, db=None, chat_id=None)`; auto-message `send_test(db, kind, message, offer_id, chat_id=None)`. The routers pass `admin.telegram_id`.

- [ ] **Step 1: Write the failing tests**
  - The first of three recipients raises `ApiTelegramException`: the other two get the message, and the call does not raise.
  - Every recipient fails with `ConnectionError`: the call raises it. `_notify_waiting_for_capacity` relies on that to try again.
  - One fails with `ConnectionError`, one succeeds: no error.
  - `send_message_to_user` and `send_photo_to_user` send while no admin is linked.
  - A test message goes to the chat of the admin who pressed the button. Without a link the error is `Link your Telegram in My profile first`.
  - The stale top-up reminder reaches the second admin when the first one fails.
  - Kinds, one assertion per caller: `messages` for the copy of a customer notification, a taken test service, and the two unused approval cards; `system` for the ledger report, a failed order, an order waiting for capacity, the channel check, a failed test service, and a card that could not be sent.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** An order waiting for capacity is a system alert because a paid order is stuck and must reach someone. Log errors with `safe_error_text`.
- [ ] **Step 4: Check** `grep -rn "TELEGRAM_ADMIN_ID" src`. Expected: only `config.py`, `config_setting/`, `admins/first_owner.py`, `admins/reset_owner.py`, `admins/directory.py`.
- [ ] **Step 5: Run all backend tests.** Expected: PASS.
- [ ] **Step 6: Commit** `feat(bot): send alerts to every admin who wants them`

### Task 9: Linking Telegram

**Files:**
- Create: `src/admins/link.py`, `src/telegram/admin/link_handlers.py`, `src/telegram/admin/link_notice.py`, `src/telegram/topup/command_menu.py`
- Modify: `src/admins/{router,schemas,service}.py`, `src/telegram/user/user_handlers.py`, `src/telegram/topup/handlers.py`
- Test: `tests/test_admin_link.py`, `tests/test_admin_link_bot.py`; add `src.telegram.admin.link_handlers` to `HANDLERS` in `tests/test_bot_access.py`

**Interfaces:**
- Consumes: `service.cancel_codes`, `service.confirm_password`.
- Produces in `link.py`: `create_code(db, admin_id: int) -> str` (`secrets.token_urlsafe(16)`); `redeem(db, code: str, telegram_id: int, telegram_username: Optional[str]) -> LinkChange`; `unlink(db, admin_id: int, *, actor_id: int, ip: str) -> LinkChange`; `LinkChange(NamedTuple)`: `admin_id`, `username`, `old_id`, `new_id`; errors `BadCode`, `AlreadyLinked`.
- Produces: `link_notice.link_changed(change: LinkChange) -> None`; `command_menu.refresh_all() -> None`, `command_menu.refresh_one(telegram_id: Optional[int]) -> None`, `command_menu.payment_bot_url() -> Optional[str]`, which returns a remembered value and never calls Telegram.
- Produces the four `telegram-link` routes. POST takes `current_password`, returns `{"url": str, "expires_at": datetime}`. `MeResponse` gets `telegram_available: bool` and `payment_bot_url: Optional[str]`.

- [ ] **Step 1: Write the failing tests**
  - A code works once. After 10 minutes, after a newer code, after a password change or reset, and for a disabled admin: `BadCode`.
  - The database holds only the SHA-256 of the code.
  - An account linked to another admin: `AlreadyLinked`, both rows unchanged, and the code still works for another account.
  - Two redeems of one code: one wins.
  - Bot: a group message is not redeemed. In a private chat the handler answers without the channel check or a customer row. Used, expired and invented codes get the same text. With `assertLogs` on the root logger, no record contains the code, also when it is sent in a group.
  - `link_changed` writes to the old account, the new one and every linked owner, each once, whatever their preferences.
  - Telegram raises in `link_notice` and `command_menu`: link, unlink and disable still answer 200 and are saved.
  - Without a bot token or bot name: POST answers 409 `The Telegram bot is not set up`, and `telegram_available` is false.
  - Unlinking by an owner writes `telegram_unlinked` with the old ID.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement `link.py`.** Redeem with one conditional update (`code_hash` matches, `used_at` is null, `expires_at` is later than now), then set `telegram_id` in the same transaction. A unique violation rolls both back.
- [ ] **Step 4: Implement the bot part.** Handler: `commands=["start"]`, `chat_types=["private"]`, and a `func` that matches `^/start link_[A-Za-z0-9_-]+$`. The folder `admin/` loads before `user/`, so it runs first. In `IsSubscribedUser.get_referral_user`, return early for a `link_` text, above the line that logs the referral code. The bot name comes from `bot_user_name(db)`, which the invite campaign uses.
- [ ] **Step 5: Move `register_payment_bot_commands` to `command_menu.refresh_all`,** with one `try` per admin. It also remembers the payment bot's address from `get_me()`. Non-admins get their menu removed with `delete_my_commands` for their chat.
- [ ] **Step 6: Call `link_changed` and `refresh_one` from the routes through `BackgroundTasks`,** also when an admin is enabled or disabled, so the answer never waits for Telegram. `reset_owner` does not call them: it must not start or use the bots.
- [ ] **Step 7: Run all backend tests.** Expected: PASS.
- [ ] **Step 8: Commit** `feat(admins): link Telegram with a one-time code`

### Task 10: A notification is decided once

**Files:**
- Modify: `src/notification/service.py`, `src/telegram/admin/admin_handlers.py`
- Test: `tests/test_admin_notification_handlers.py`

**Interfaces:**
- Produces: `claim_decision(db, notification_id: int, *, status: NotificationStatus, approve: bool) -> bool`.

- [ ] **Step 1: Write the failing tests.** Approve twice: one `send_message` to the customer, and the second card says `Already handled`. Approve then decline: the status stays `sent`. A failed send leaves `failed`, as today.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** a conditional update on `status = pending` and `approve` not true, made before sending. Approving claims straight to `sent`, and a failed send then sets `failed`. Never leave a row `pending` with `approve = true`: `notification_jobs` picks those up and would send it again.
- [ ] **Step 4: Run all backend tests.** Expected: PASS.
- [ ] **Step 5: Commit** `fix(bot): decide a customer notification only once`

---

## Stage 3: Panel

Follow `panel/PRODUCT.md` and the existing pages: `PageHeader`, `CustomGrid`, `components/tabs`, `components/modal`, the Formik fields. Tests sit next to the page.

### Task 11: The signed-in admin, menu and routes

**Files:**
- Create: `panel/src/store/reducers/me/index.js`, `panel/src/store/action/me/index.js`, `panel/src/utils/preferences.js`, `panel/src/layout/AdminGate.js`, `panel/src/layout/ChangePassword.js`, `panel/src/routes/OwnerRoute.js`, `panel/src/routes/StartPage.js`, `panel/src/services/adminService.js`
- Modify: `routes/index.js`, `layout/{index,Sidebar,MenuConfig}.js`, `pages/login/index.js`, `components/httpService/{index,Http,api}.js`, `store/{types,reducers}/index.js`, `services/referralService.js`, `pages/campaigns/invite/index.js`, `pages/settings/add_edit/Telegram.js`, `pages/payments/index.js` and the forms that offer payment-account edits (all under `panel/src/`)
- Test: `layout/adminGate.test.js`, `layout/MenuConfig.test.js`, `routes/startPage.test.js`

**Interfaces:**
- Produces: `state.me` (the `MeResponse` or null); `loadMe()`, `saveMe(values)`; `useMe()`; `setPreferences({ time_zone, date_format, rows_per_page })` and `preferences()` with defaults `Asia/Tehran`, `jalali`, `10`. The action creators call `setPreferences`, so code outside React reads current values and pages need no Provider in tests.
- Produces: `visibleGroups(role)` in `MenuConfig.js`; items carry `owner: true`: Zones, Hosts, Inbounds, Inbound Configs, Admins (new, icon `admin_panel_settings`), Settings.

- [ ] **Step 1: Write the failing tests**
  - The gate shows no page before `/admin/me` answers, and a "Try again" button when it fails.
  - With `must_change_password`, only the change-password form shows. After it succeeds the new token is stored and the page opens.
  - An admin's menu has none of the owner items, and `/hosts` shows `Only owners can open this page` without requesting `/hosts`.
  - `StartPage`: `reports` for an admin opens `/reports`; `settings` for an admin falls back to `/dashboard`.
  - Signing in after opening `/orders/5` returns there; after `/` it opens the start page.
  - A 400 on the password form keeps the token in local storage.
- [ ] **Step 2: Run** `CI=true yarn test --watchAll=false`. Expected: FAIL.
- [ ] **Step 3: Implement.** Login goes to the page asked for, else to `/start`, a route inside the gate; `CheckRoute` also goes to `/start`. A 403 with `password_change_required` loads `me` again. Show the 429 text on the login form and on password forms. The avatar menu gets `My profile` above `Logout`, and the bottom of the sidebar shows the name, both opening `/profile`. The invite page reads `GET /campaigns/invite/text`. The Telegram settings tab loses `TELEGRAM_ADMIN_ID` from schema, form and field, and says `Admins link their own Telegram in My profile`. Hide payment-account add, edit and delete from admins.
- [ ] **Step 4: Run tests and** `CI=true yarn build`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(panel): load the admin, hide owner pages, force a password change`

### Task 12: My profile

**Files:**
- Create: `panel/src/pages/profile/{index,Profile,Security,Telegram,Preferences}.js`, `panel/src/components/one_time_secret/index.js`
- Test: `panel/src/pages/profile/profile.test.js`

**Interfaces:**
- Consumes: `useMe`, `saveMe`, the routes of Tasks 4 and 9.
- Produces: `<OneTimeSecret label value note />` with a copy button; `<ConfirmPassword open title onConfirm onClose />`, whose `onConfirm(password)` returns a promise and which shows a 400 or 429 text in the dialog.

- [ ] **Step 1: Write the failing tests.** Each tab sends only its own fields. Security: a mismatch of the repeated password is caught before sending; success stores the new token; "Sign out everywhere" asks first. Telegram: linked shows the username and "Unlink"; not linked asks for the password, then shows the link, its expiry and the payment-bot link; `telegram_available: false` shows the reason and no button. Preferences: saving calls `setPreferences`; the zone list contains the saved zone when `Intl.supportedValuesOf` is missing.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the layout drawn in the spec. After a link is created, load `me` every 5 seconds until it is linked, the code expires or the tab closes.
- [ ] **Step 4: Run tests and build.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(panel): my profile`

### Task 13: Admins and activity

**Files:**
- Create: `panel/src/pages/admins/{index,columns,Activity,activityText}.js`, `panel/src/pages/admins/add_edit/index.js`
- Modify: `panel/src/routes/index.js`, `panel/src/pages/payments/columns.js`
- Test: `panel/src/pages/admins/admins.test.js`

**Interfaces:**
- Consumes: `OneTimeSecret`, `ConfirmPassword`.

- [ ] **Step 1: Write the failing tests.** The status is `Disabled` before `Must change password` before `Active`. Creating shows the temporary password once, and closing the dialog removes it from the page. One's own row offers no Disable, Reset or role change. The password is asked for when the role changed, not when only the name did. `activityText` has a sentence for every action name of Task 3, and shows an unknown one as it is. The payments table shows `Rejected by sara` or `Approved by sara` from `reviewed_by`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** as drawn in the spec, with the phone cards the other grids have.
- [ ] **Step 4: Run tests and build.** Expected: PASS.
- [ ] **Step 5: Check in the browser** with `ELORA_CHECK_MODE=1` and the development database, at desktop and 375 px width: first owner signs in, creates an admin, that admin is forced to change the password, sees no owner pages, and is signed out when disabled.
- [ ] **Step 6: Commit** `feat(panel): manage admins and see their activity`

---

## Stage 4: Preferences

### Task 14: Time zone and calendar

**Files:**
- Create: `panel/src/utils/moments.js`, `panel/src/utils/tehranDays.js`
- Modify: `utils/index.js` (remove `getDayPersian`), every file that `grep -rln "getDayPersian\|Asia/Tehran" panel/src` lists, `components/formik/date_picker/index.js`, `pages/{payments,users,reports,transactions,dashboard,discounts,accounts,orders}`
- Test: `utils/moments.test.js`, `utils/tehranDays.test.js`; adapt `utils/time.test.js`, `pages/dashboard/range.test.js`, `pages/reports/reports.test.js`, `pages/payments/paymentsFollowups.test.js`, `pages/discounts/discountFormat.test.js`

**Interfaces:**
- Produces in `moments.js`: `showMoment(value, { time = true } = {}) -> string`; `showDay('YYYY-MM-DD') -> string` (calendar only, never moved to another zone); `toPicked(value) -> dayjs|null`; `fromPicked(picked, previous) -> dayjs`, the instant of the picked day in the admin's zone at the time of day of `previous`, or 00:00.
- Produces in `tehranDays.js`: `startOfDay(picked)`, `endOfDay(picked)`, `nextDay(picked)`, each an ISO string or null; `today() -> dayjs`.
- Changes: `DatePicker` holds a moment by default and uses `toPicked` and `fromPicked`. With the prop `day` it holds a calendar day, as today.

- [ ] **Step 1: Write the failing tests.** Run them with `TZ=America/New_York` and `TZ=Asia/Tehran`.

```js
const at = (time_zone, date_format) => setPreferences({ time_zone, date_format });

test('one instant in two zones and both calendars', () => {
  at('Asia/Tehran', 'jalali');
  expect(showMoment('2026-12-24T21:00:00')).toBe('1405/10/4 00:30');
  at('Asia/Tehran', 'gregorian');
  expect(showMoment('2026-12-24T21:00:00')).toBe('2026-12-25 00:30');
  at('Europe/Berlin', 'gregorian');
  expect(showMoment('2026-12-24T21:00:00')).toBe('2026-12-24 22:00 GMT+1');
  expect(showMoment('2026-12-24T21:00:00', { time: false })).toBe('2026-12-24');
  expect(showMoment(null)).toBe('No Date');
});

test.each(['Asia/Tehran', 'America/Los_Angeles', 'Asia/Beirut'])(
  'the picked day is the day shown, in %s',
  (zone) => {
    at(zone, 'gregorian');
    // 2026-03-29 has no midnight in Beirut
    ['2026-03-29', '2026-12-31'].forEach((day) => {
      const instant = fromPicked(dayjs(day), null).toISOString();
      expect(showMoment(instant, { time: false })).toBe(day);
      expect(toPicked(instant).format('YYYY-MM-DD')).toBe(day);
    });
  }
);

test('day filters are Tehran days for everyone', () => {
  at('America/Los_Angeles', 'gregorian');
  expect(startOfDay(dayjs('2026-12-24'))).toBe('2026-12-23T20:30:00.000Z');
  expect(endOfDay(dayjs('2026-12-24'))).toBe('2026-12-24T20:29:59.999Z');
  expect(nextDay(dayjs('2026-12-24'))).toBe('2026-12-24T20:30:00.000Z');
});
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The zone label comes from `Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'short' })`. If `fromPicked` lands on another day because the hour does not exist, move forward an hour until it is the picked day.
- [ ] **Step 4: Replace the callers.** Moments use `showMoment`: tables, order details, statement, campaigns, account expiry, hourly points in `Usages.js`, and "Updated" on the dashboard. Labels of whole days use `showDay`. The dashboard chart keeps Tehran hours. Filters in payments, users, transactions, reports and the dashboard use `day` pickers and `tehranDays`, with `Tehran days` beside them, and the reports page starts from `today()`. Paid date, account expiry and discount dates use moment pickers, and the "until" date in `offerSummary` uses `showMoment`.
- [ ] **Step 5: Check** `grep -rn "getDayPersian\|Asia/Tehran" panel/src --include=*.js | grep -v test`. Expected: only `utils/preferences.js`, `utils/tehranDays.js` and the dashboard chart.
- [ ] **Step 6: Run tests in both zones, and the build.** Expected: PASS.
- [ ] **Step 7: Commit** `feat(panel): show times in each admin's zone and calendar`

### Task 15: Help language and rows per table

**Files:**
- Modify: `panel/src/pages/help/index.js`, `panel/src/components/grid_data/GridDesktop.js`
- Test: `panel/src/pages/help/help.test.js` (or the existing test there), `panel/src/components/grid_data/rows.test.js`

- [ ] **Step 1: Write the failing tests.** Operators' help opens in `me.language`, and the switch sends `PUT /admin/me` with `language`; if saving fails the page still switches. The customer guide uses `helpLang` in local storage and never requests `/admin/me`. A table asks for `limit=20` when the preference is 20, in server and local paging.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The first page size is `preferences().rows_per_page`. Changing it in a table does not save it.
- [ ] **Step 4: Run tests and build.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(panel): help language and table size follow the profile`

---

## Stage 5: Documents and final checks

### Task 16: Help, deployment and product documents

**Files:**
- Create: `docs/help/{en,fa}/operators/how-to/manage-admins.md`, `my-profile.md`, `link-telegram.md`
- Modify: `docs/help/{en,fa}/operators/how-to/verify-a-top-up.md`, `docs/help/manifest.json`, `docs/deployment/{install,backups,update-and-roll-back}.md`, `docs/development.md`, `README.md`, `.env.example`, `install.sh`, `deploy/elora`, `panel/PRODUCT.md`

- [ ] **Step 1: Read `docs/help/CONTRIBUTING.md`.** Write the three pages in both languages from the finished screens. Say that a temporary password is shown once, that admins are disabled and never deleted, that the payment bot must be opened once, and what an owner does when nobody can sign in.
- [ ] **Step 2: Correct `verify-a-top-up.md` in both languages.** It covers `src/topup/`, `src/telegram/topup/` and the payments page. "Only the admin account set in the panel's settings can decide in the bot" becomes: every admin who linked Telegram in **My profile**. Add that several admins can get the card, that the first decision counts, that only owners change bonus rules, and where the panel shows who decided.
- [ ] **Step 3: Add the pages to the manifest.** Move `src/admins/` out of `pending`; cover it and the folders `panel/src/pages/profile/` and `panel/src/pages/admins/`.
- [ ] **Step 4: Update the other documents** as the spec's "Also to change" and "Going back" say. `backups.md`: a restore brings back the admins and passwords of that time. `install.sh` and `elora install` advise changing the first password. On update, `install.sh` no longer warns about `SUDO_PASSWORD`; it says that the line only creates the first owner. `.env.example` is a template and may be edited; `.env` may not.
- [ ] **Step 5: Commit** `docs: admins, profiles and recovery`
- [ ] **Step 6: Run** `python scripts/check_help.py --base origin/main` (it compares commits) and `python -m unittest tests.test_check_help`. Expected: PASS.

### Task 17: Final checks

- [ ] **Step 1: Run everything in `.claude/skills/run-checks/SKILL.md`.** Report anything that cannot run on this computer as not run.
- [ ] **Step 2: Upgrade a database made by the last release** (`python scripts/previous_release_head.py`), start with `ELORA_CHECK_MODE=1`, and sign in with the `.env` login. Expected: one owner, and an old token answers 401.
- [ ] **Step 3: Security review** of the whole branch by `backend-design:security-reviewer`, as `CLAUDE.md` requires. Fix what it confirms, with a test for each fix.
- [ ] **Step 4: Compare the branch with the spec's "Must not happen" list.** Name the test that proves each line.
- [ ] **Step 5: Ask the owner** before pushing and opening the pull request to `main`.
