# Bulk Promotional Campaigns Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the paste-IDs bulk send with campaigns. A campaign is sent to a user segment, written in a Telegram HTML editor with a button builder, and comes with a test send, delivery stats, cancel, and duplicate.

**Architecture:** A new `src/campaign/` feature owns the `campaign` table, the segment queries, and its API. Creating a campaign writes one `notification` row per recipient with `campaign_id` set. The existing `process_pending_notifications` job keeps delivering them, but now reports real failures, retries on rate limits, skips canceled rows, and sends system notifications first. The panel gets a Campaigns list page and a `/campaigns/new` composer page. All pure logic (sanitizing, length counting, the keyboard JSON) lives in small tested JS modules.

**Tech Stack:** Python 3.9, FastAPI 0.95, Pydantic v1, SQLAlchemy 2.0, Alembic, pyTelegramBotAPI. React 18 (CRA), MUI 5, Formik + Yup, react-router 6.22 (`BrowserRouter`), yarn.

**Spec:** `docs/superpowers/specs/2026-12-10-bulk-campaigns-design.md`. Read it first. Section 12 (U1–U12) holds the UI requirements that Tasks 8–9 cite.

## Global Constraints

- Python 3.9: no `match`, and no `X | Y` unions at runtime. Pydantic v1 (`@validator`, `class Config: orm_mode = True`, `.dict()`).
- One new Alembic revision with `down_revision = "d3a8f61c2e47"` (the current single head). Never edit existing revisions or `.env` files.
- Tests: `python -m unittest discover -s tests -p "test_*.py"` uses in-memory SQLite. Never call `Base.metadata.create_all()` without `tables=`.
- Panel: no new npm dependencies. `CI=true yarn build` must pass, because warnings fail the build. Labels are in English.
- Telegram HTML allowlist: `b, strong, i, em, u, ins, s, strike, del, tg-spoiler, code, pre, blockquote, a[href]`. Text limit is 4096 and caption limit is 1024, both counted in UTF-16 code units of the visible text. Buttons: ≤ 8 per row, ≤ 100 in total, `text` 1–64 characters, exactly one of `url` (`http`, `https` or `tg` scheme) or `callback_data` (≤ 64 bytes).
- `{first_name}` is cut to 32 characters, then `html.escape`d, then substituted with `str.replace` (never `.format`). If the template contains `{first_name}`, the limit drops by 200.
- Bulk rows use `type=general, status=pending, approve=True, send_to_admin=False, level=0`.
- All campaign endpoints use `Depends(Admin.get_current)`.
- "Active account" means `src.users.service.active_account_condition(now)`. Reuse it and don't redefine it. Note that it also treats `data_limit <= 0` as unlimited. "Purchase" means an `Order` with status `PAID` or `COMPLETED`.
- Times use `datetime.utcnow()`.
- Telegram sending and handler changes need a `backend-design:security-reviewer` pass before merge (Task 10).

## Review Focus

1. **A user with no `first_name` (None), or one with `<`, `&` or 200 characters in it:** the message renders with an empty or escaped, cut-down name and never breaks the HTML. Tested in Task 3.
2. **A user with several accounts, one active and one expired 5 days ago:** they are in `active` and `expiring_soon` as the dates say, **not** in `expired_recently`, and they are counted once. Tested in Task 2.
3. **Cancel pressed while the job is mid-batch:** rows canceled after they were loaded are never sent, and their `canceled` status is not overwritten. Tested in Task 4.
4. **Persian text plus emoji near the caption limit:** an emoji counts as 2 (UTF-16) on both server and panel, so the two agree with Telegram. Tested in Tasks 3 and 7.
5. **An admin typing a literal `<` (e.g. "<10GB") in the message:** the panel preview shows it as text and doesn't drop it, and a test send shows Telegram's parse error inline. Tested in Task 7; the inline error is in Task 9.

---

## File Structure

**Backend**
- Create `src/campaign/__init__.py`, `models.py` (the `Campaign` table), `schemas.py` (enums, request and response models, validators), `segments.py` (segment conditions and recipient query), `service.py` (render, create, list with counts, cancel, test send), and `router.py`.
- Create `src/migration/alembic/versions/<rev>_add_campaign.py`.
- Modify:
  - `src/notification/models.py`: add `campaign_id`.
  - `src/notification/service.py`: add the `system_first` sort option and a `campaign_id` filter.
  - `src/notification/router.py`: add the `campaign_id` query param.
  - `src/utils/telebot.py`: the keyboard reader accepts rows.
  - `src/telegram/utils.py`: send helpers return a status, and add `edit_or_send`.
  - `src/jobs/notification_jobs.py`: the sending loop.
  - `src/telegram/user/user_handlers.py`: `buy_service_step_1` uses `edit_or_send`.
  - `src/__init__.py`: wire the router.
- Tests:
  - Create `tests/campaign_db.py`: an engine plus a `@compiles(JSONB, "sqlite")` shim.
  - Create `tests/test_campaign_segments.py`, `tests/test_campaign_service.py`, `tests/test_notification_sending.py`, and `tests/test_telegram_keyboard.py`.

**Panel** (`panel/src/pages/campaigns/`)
- `telegramHtml.js` and its test: sanitize, visible length, wrap selection, link check.
- `keyboardBuilder.js` and its test: actions, rows ↔ JSON, limits.
- `campaignFormat.js` and its test: segment labels, delivery estimate, progress.
- `index.js` (list page) and `columns.js`.
- `new/index.js` (composer page), `new/Editor.js`, `new/Preview.js`, `new/ButtonBuilder.js`, `new/SendConfirm.js`.
- Modify `components/httpService/api.js`, `routes/index.js`, `layout/MenuConfig.js`, and `pages/notifications/index.js`. Delete `pages/notifications/bulk_send/`.

---

### Task 1: Campaign table, `notification.campaign_id`, test DB helper

**Files:**
- Create: `src/campaign/__init__.py` (empty), `src/campaign/models.py`, `src/campaign/schemas.py` (enums only in this task)
- Create: `src/migration/alembic/versions/a7c2e9b4d1f0_add_campaign.py`
- Modify: `src/notification/models.py` (add column and relationship)
- Create: `tests/campaign_db.py`
- Test: `tests/test_campaign_service.py` (first test only)

**Interfaces:**
- Produces:
  - `src.campaign.schemas.CampaignSegment(str, Enum)` with values `all, active, has_balance, expired_recently, expiring_soon, never_bought, lapsed_buyers`, and `SEGMENTS_WITH_DAYS = {expired_recently, expiring_soon, lapsed_buyers}`.
  - `CampaignStatus(str, Enum)`: `sending, completed, canceled`.
  - `src.campaign.models.Campaign` (table `campaign`) with columns exactly as in spec §5. `keyboard` is `sqlalchemy.JSON`, nullable. `status` defaults to `sending`.
  - `Notification.campaign_id`: `Integer, ForeignKey("campaign.id"), nullable=True, index=True`.
  - `tests.campaign_db.make_engine(extra_tables=())`: SQLite in memory, creating the tables of `User, Account, Order, Service, Campaign, Notification` (via `Model.__table__`), plus `extra_tables`. The module registers `@compiles(JSONB, "sqlite")` so it renders as `JSON`.

- [ ] **Step 1: Write the failing test** `TestCampaignTables.test_notification_links_to_campaign`. Create a `Campaign(name="x", segment=CampaignSegment.all, message="m", total_recipients=1, created_by="admin")` and a `Notification(user_id=1, campaign_id=c.id, type=NotificationType.general, level=0, keyboard=[[{"text": "a", "url": "https://a"}]])`, commit, then assert `n.campaign_id == c.id` and that `n.keyboard` round-trips.
- [ ] **Step 2: Run** `python -m unittest tests.test_campaign_service -v`. Expected: ImportError for `src.campaign`.
- [ ] **Step 3: Implement** the enums, the `Campaign` model, the `Notification.campaign_id` column, and `tests/campaign_db.py`. Import `src.campaign.models` wherever `Notification`'s FK needs the table registered. Import it in `src/notification/models.py`, or make sure `src/database`'s model import list includes it; follow how the other models are imported for Alembic autogenerate.
- [ ] **Step 4: Write the migration.** It creates `campaign`, adds `notification.campaign_id` (nullable, FK, index) and both enum types, and drops them in `downgrade`. Run `alembic upgrade head` then `alembic downgrade -1` against a scratch DB (a SQLite file via `SQLALCHEMY_DATABASE_URL`). Expected: both succeed.
- [ ] **Step 5: Run** the test. Expected: PASS. Also run the full suite. Expected: it still passes.
- [ ] **Step 6: Commit** `feat(campaign): add campaign table and notification.campaign_id`

### Task 2: Segment queries

**Files:**
- Create: `src/campaign/segments.py`
- Test: `tests/test_campaign_segments.py`

**Interfaces:**
- Consumes: `CampaignSegment` (Task 1), `src.users.service.active_account_condition`.
- Produces:
  - `segment_condition(segment: CampaignSegment, days: Optional[int], now: datetime)`: a SQLAlchemy boolean over `User`, or `None` for `all`.
  - `recipients_query(db: Session, segment: CampaignSegment, days: Optional[int], now: Optional[datetime] = None) -> Query`: `User` rows with the base filter (`enable`, not `banned`, `telegram_chat_id IS NOT NULL`) plus the segment condition.
  - `count_recipients(db, segment, days) -> int`.

The rules come verbatim from spec §7. Use `EXISTS` subqueries only, no joins, so each user is counted once. `lapsed_buyers` is "has a purchase" AND "no purchase with `created_at >= now - days`".

- [ ] **Step 1: Write the failing tests.** Fixed `now`, with users set up as follows:
  - u1: an active account that expires in 3 days.
  - u2: an account that expired 5 days ago, and no other account.
  - u3: an account that expired 5 days ago **and** an active account.
  - u4: `balance=500`, no accounts.
  - u5: banned, with an active account.
  - u6: `telegram_chat_id=None`.
  - u7: a COMPLETED order 40 days ago.
  - u8: an OPEN order only.
  - u9: an account at `used_traffic == data_limit`.

  Tests:
  - `test_all_skips_banned_and_chatless`: `all` excludes u5 and u6.
  - `test_active`: equals {u1, u3}. u9 is not active.
  - `test_has_balance`: {u4}.
  - `test_expired_recently_30`: {u2}. u3 is excluded because it has an active account, and u9 is excluded because it hasn't expired (it's over quota).
  - `test_expiring_soon_7`: {u1}.
  - `test_never_bought`: includes u8, excludes u7.
  - `test_lapsed_buyers_30`: {u7}. With `days=60` it is empty.
  - `test_count_matches_query`: `count_recipients == recipients_query(...).count()` for every segment.
- [ ] **Step 2: Run** `python -m unittest tests.test_campaign_segments -v`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement** `segments.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(campaign): segment recipient queries`

### Task 3: Schemas, validation, rendering, keyboard reader

**Files:**
- Modify: `src/campaign/schemas.py`, `src/utils/telebot.py:27-39`
- Create: `src/campaign/service.py` (only `render_message` and `visible_length` in this task)
- Test: `tests/test_campaign_service.py`, `tests/test_telegram_keyboard.py`

**Interfaces:**
- Produces:
  - Constants `TEXT_LIMIT=4096`, `CAPTION_LIMIT=1024`, `NAME_MAX=32`, `NAME_HEADROOM=200`.
  - `CampaignButton(BaseModel)`: `text`, `url: Optional[str]`, `callback_data: Optional[str]`. It has validators for exactly one of url or callback_data, the url scheme, and the length limits.
  - `CampaignContent(BaseModel)`: `message: str`, `keyboard: Optional[List[List[CampaignButton]]]`, `photo_url: Optional[str]`. It has validators for the row and total limits, the http(s) photo URL, and the visible-length limit (caption limit when there is a photo, minus headroom when `{first_name}` is present). The raw `len(message) <= 4096`.
  - `CampaignCreate(CampaignContent)`: plus `name` (1–128 characters), `segment: CampaignSegment`, and `segment_days: Optional[int]`. `segment_days` must be 1–365 when the segment is in `SEGMENTS_WITH_DAYS`, and is forced to `None` otherwise.
  - `SegmentCountRequest`: `segment`, `segment_days`, with the same validator.
  - `CampaignResponse` (orm_mode): all `Campaign` columns plus `counts: Dict[str, int]` (keys `sent, pending, failed, canceled`).
  - `CampaignsResponse`: `campaigns`, `total`.
  - `src.campaign.service.visible_length(html: str) -> int`: strips tags, `html.unescape`s, and returns the UTF-16 code-unit count, `len(s.encode("utf-16-le")) // 2`.
  - `render_message(template: str, first_name: Optional[str]) -> str`.
  - `KeyboardFactory.from_json_string(keyboard: list) -> InlineKeyboardMarkup`: a list of dicts becomes one row, and a list of lists becomes rows. Each button reads `url` and `callback_data` with `.get()`.

- [ ] **Step 1: Write the failing tests.**
  - `test_render_escapes_and_truncates`:
    - `render_message("Hi {first_name}!", "<Ali&Co>")` equals `"Hi &lt;Ali&amp;Co&gt;!"`.
    - With a 200-character name, the substituted part equals `html.escape(name[:32])`.
    - `render_message("{first_name} {first_name}", None)` equals `" "`.
    - `render_message("a {b} {first_name}", "X")` equals `"a {b} X"`.
  - `test_visible_length_counts_utf16`: `visible_length("<b>سلام</b> 😀")` equals `7` (4 + 1 + 2), and `visible_length("a &lt; b")` equals `5`.
  - `test_content_rejects_both_url_and_callback`, `test_content_rejects_nine_buttons_in_row`, `test_content_rejects_javascript_url`, `test_caption_limit_with_photo` (1025 visible characters plus a photo raises; without a photo it passes), and `test_headroom_when_placeholder` (visible 3900 plus `{first_name}` raises; without the placeholder it passes).
  - `test_create_requires_days_for_expired_recently`, and `test_days_dropped_for_all`.
  - In `tests/test_telegram_keyboard.py`:
    - `test_flat_list_is_one_row`: the old format `[{"text":"a","url":"https://a","callback_data":None}]` gives 1 row with 1 button.
    - `test_rows_format`: `[[{"text":"a","callback_data":"main_menu:"}],[{"text":"b","url":"https://b"},{"text":"c","callback_data":"buy_service"}]]` gives `markup.keyboard` with lengths `[1, 2]`.
- [ ] **Step 2: Run** both test modules. Expected: FAIL.
- [ ] **Step 3: Implement** the schemas, `visible_length`, `render_message`, and the `from_json_string` change.
- [ ] **Step 4: Run** the tests. Expected: PASS. Also run the full suite.
- [ ] **Step 5: Commit** `feat(campaign): content validation, message rendering, row keyboards`

### Task 4: Honest sending (helpers, job loop, ordering)

**Files:**
- Modify: `src/telegram/utils.py:79-118`, `src/jobs/notification_jobs.py:136-209`, `src/notification/service.py` (sort option)
- Test: `tests/test_notification_sending.py`

**Interfaces:**
- Produces:
  - Constants `SEND_OK="ok"`, `SEND_RETRY="retry"`, `SEND_FAILED="failed"` in `src/telegram/utils.py`.
  - `send_message_to_user(...)` and `send_photo_to_user(...)` keep their signatures and now return one of these. `ApiTelegramException` with `error_code == 429` gives retry, any other exception gives failed, and `bot` being falsy gives failed.
  - `NotificationSortingOptions["system_first"] = Notification.campaign_id.isnot(None).asc()`.
  - `process_pending_notifications()`:
    - Fetch with `sort=[system_first, modified]`.
    - For each row, `db.refresh(row)` and skip it unless the status is still `pending`.
    - Send.
    - On ok, set `sent`. On retry, leave it `pending` and `break`. On failed, set `failed`.
    - The admin copy (`send_to_admin`) is sent only after a successful send.

- [ ] **Step 1: Write the failing tests.** Patch `notification_jobs.GetDB` to yield a SQLite session from `tests.campaign_db.make_engine()`, and patch `notification_jobs.utils.send_message_to_user`, `send_photo_to_user` and `send_message_to_admin` with `MagicMock`s.
  - `test_failed_send_marks_failed`: the helper returns `"failed"`, so the row becomes `failed`.
  - `test_ok_send_marks_sent`.
  - `test_rate_limit_leaves_pending_and_stops`: three rows. The first returns `"retry"`, so all three stay `pending` and the helper is called exactly once.
  - `test_row_canceled_after_load_is_skipped`: the helper's `side_effect` for row 1 sets row 2 to `canceled` through a second session and returns `"ok"`. Row 2 stays `canceled`, and the helper is called once.
  - `test_system_notifications_first`: a campaign row is modified earlier than a system row, and the system row is sent first (check the order of `chat_id`s in the mock calls).
  - `test_helper_maps_429`: patch `utils.bot.send_message` to raise `ApiTelegramException` with `error_code=429`, so the helper returns `"retry"`. With 403 it returns `"failed"`.
- [ ] **Step 2: Run** `python -m unittest tests.test_notification_sending -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the helper return values, the sort option, and the loop changes.
- [ ] **Step 4: Run** the tests. Expected: PASS. Also run the full suite, because other callers of the helpers ignore the return value and nothing else should change.
- [ ] **Step 5: Commit** `fix(notifications): mark failed sends, retry on 429, skip canceled rows, send system first`

### Task 5: Campaign service and API

**Files:**
- Modify: `src/campaign/service.py`, `src/notification/service.py` (`campaign_id` filter in `get_notifications`), `src/notification/router.py` (`campaign_id: int = 0` param), `src/__init__.py` (include `campaign_router` with `prefix="/api"`, `tags=["Campaign"]`)
- Create: `src/campaign/router.py`
- Test: `tests/test_campaign_service.py`

**Interfaces:**
- Consumes: `recipients_query`/`count_recipients` (Task 2), `render_message`/schemas (Task 3), `KeyboardFactory.from_json_string`, and the `SEND_*` constants (Task 4).
- Produces:
  - `class EmptySegmentError(EloraApplicationError)` in `src/campaign/service.py`.
  - `create_campaign(db, data: CampaignCreate, admin_username: str) -> Campaign`: one commit for the campaign plus all notifications. It raises `EmptySegmentError` before writing anything. `keyboard` is stored as plain lists of dicts with `None` keys dropped.
  - `campaign_counts(db, campaign_ids: List[int]) -> Dict[int, Dict[str, int]]`: one `GROUP BY campaign_id, status` query, with missing statuses set to 0.
  - `list_campaigns(db, offset, limit) -> Tuple[List[Campaign], int]`: newest first.
  - `to_response(campaign, counts) -> CampaignResponse`: reports `status="completed"` when the stored status is `sending` and `counts["pending"] == 0`.
  - `cancel_campaign(db, campaign) -> int`: a bulk `UPDATE` from `pending` to `canceled` for that campaign. It sets `campaign.status = canceled` and returns the number of rows changed. Calling it again returns 0.
  - `send_test(content: CampaignContent) -> Optional[str]`:
    - Renders with `first_name="Admin"`.
    - Sends with `utils.bot` to `TELEGRAM_ADMIN_ID`, with `parse_mode="html"` and the keyboard.
    - Returns `None` on success, or the `ApiTelegramException.description` text on failure.
    - Returns `"Telegram bot is not configured"` when `bot` or the admin ID is missing.
  - Routes, from spec §8:
    - `POST /campaigns/preview_count` returns `{count}`.
    - `POST /campaigns/test_send` returns `{ok: bool, error: Optional[str]}`, always 200.
    - `POST /campaigns/` returns `CampaignResponse`, or 400 with `detail` on `EmptySegmentError`.
    - `GET /campaigns/?offset&limit` returns `CampaignsResponse`.
    - `GET /campaigns/{id}` returns the campaign, or 404.
    - `POST /campaigns/{id}/cancel` returns `{canceled: int}`.

- [ ] **Step 1: Write the failing tests.**
  - `test_create_writes_one_row_per_recipient`: rows equal `count_recipients`, each has `approve=True`, `send_to_admin=False`, `campaign_id` set, and the rendered message.
  - `test_create_empty_segment_raises_and_writes_nothing`.
  - `test_counts_and_completed_status`.
  - `test_cancel_only_touches_pending`: with sent, pending and failed rows, `cancel` returns the pending count, leaves the others alone, and returns 0 the second time.
  - `test_notifications_filter_by_campaign`: `get_notifications(db, campaign_id=c.id)`.
  - `test_send_test_returns_telegram_error`: patch `service.utils.bot.send_message` to raise `ApiTelegramException` with the description `"Bad Request: can't parse entities"`, and assert that text is returned.
- [ ] **Step 2: Run** the tests. Expected: FAIL.
- [ ] **Step 3: Implement** the service functions, the router, the notifications filter, and the wiring.
- [ ] **Step 4: Run** the tests. Expected: PASS. Also run the full suite, and `python -m black src tests`.
- [ ] **Step 5: Smoke-test the API.** Start the app locally, open `/docs`, and check that the six `/api/campaigns` routes are listed.
- [ ] **Step 6: Commit** `feat(campaign): create, list, cancel, test-send API`

### Task 6: "Buy service" works on photo promos

**Files:**
- Modify: `src/telegram/utils.py` (add `edit_or_send`), `src/telegram/user/user_handlers.py:424-445`
- Test: `tests/test_telegram_keyboard.py`

**Interfaces:**
- Produces: `edit_or_send(call, text: str, reply_markup, parse_mode: str = "html") -> None`. If `call.message.content_type == "photo"`, it calls `bot.send_message(call.message.chat.id, ...)`. Otherwise it calls `bot.edit_message_text(... message_id=call.message.message_id ...)`. The function lives in `utils` because `user_handlers` can't be imported in tests (its module-level `@bot` decorators fail when the token isn't set).

- [ ] **Step 1: Write the failing tests** `test_edit_or_send_photo_sends_new` and `test_edit_or_send_text_edits`. Patch `utils.bot` with a `MagicMock`, use a `SimpleNamespace` call object, and assert which method was called.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `edit_or_send`, and replace the `bot.edit_message_text(...)` call in `buy_service_step_1` with it. Leave the other handlers unchanged.
- [ ] **Step 4: Run** the tests. Expected: PASS. Also run the full suite.
- [ ] **Step 5: Commit** `fix(bot): buy-service button works on photo messages`

### Task 7: Panel logic modules

**Files:**
- Create: `panel/src/pages/campaigns/telegramHtml.js`, `keyboardBuilder.js`, `campaignFormat.js`, each with a `*.test.js` next to it

**Interfaces:**
- Produces (named exports):
  - `telegramHtml.js`:
    - `sanitizeTelegramHtml(html: string) -> string`: parses with `DOMParser`, rebuilds only allowlisted tags (and `href` on `a` when `isAllowedLink`), and escapes every text node. Disallowed elements are kept as escaped text of their original source. It converts `\n` to `<br>` for display.
    - `visibleLength(html: string) -> number`: the UTF-16 length of the text content after parsing, so `.length` on the decoded string.
    - `wrapSelection(text, start, end, open, close) -> { text, start, end }`: the returned selection covers the original inner text.
    - `isAllowedLink(url) -> boolean`: http, https, or tg.
  - `keyboardBuilder.js`:
    - `ACTIONS`: `[{id:'buy_menu', label:'Open buy menu'}, {id:'buy_service', label:'Buy service'}, {id:'main_menu', label:'Main menu'}, {id:'my_services', label:'My services'}, {id:'link', label:'Open link'}]`.
    - `buttonToJson({text, action, serviceId, url})`. The mapping:
      - `buy_menu` → `{text, callback_data:'buy_service'}`
      - `buy_service` → `{text, callback_data:\`buy_service_step_1:${serviceId}:0\`}`
      - `main_menu` → `'main_menu:'`
      - `my_services` → `'my_services:'`
      - `link` → `{text, url}`
    - `rowsToKeyboard(rows) -> Array|null`: drops empty rows, and returns `null` when nothing is left.
    - `keyboardToRows(keyboard) -> rows`: the inverse, used by Duplicate. Unknown callbacks become `link`, with an empty URL and a flag `unknown: true`.
    - `canAddButton(rows, rowIndex)`, `canAddRow(rows)`, and `MAX_PER_ROW = 8`, `MAX_BUTTONS = 100`.
  - `campaignFormat.js`:
    - `SEGMENTS`: id, label, and `needsDays` for all 7.
    - `segmentLabel(segment, days)`, e.g. `'Expired in the last 30 days'`.
    - `deliveryEstimate(count, perMinute = 60)`: `'under a minute'`, `'about 12 min'`, or `'about 1 h 25 min'`.
    - `limitFor({ hasPhoto, hasPlaceholder })`: 4096 or 1024, minus 200 when there is a placeholder.

- [ ] **Step 1: Write the failing tests.**
  - `sanitizeTelegramHtml('<b>x</b><script>alert(1)</script>')` contains no `<script` element, and shows `&lt;script&gt;`.
  - `<img src=x onerror=alert(1)>` produces no `<img`.
  - `<a href="javascript:alert(1)">x</a>` produces no `href="javascript`.
  - `'<10GB'` keeps the text `<10GB`, which is Review Focus 5.
  - `visibleLength('<b>سلام</b> 😀') === 7`.
  - `wrapSelection('hello', 0, 5, '<b>', '</b>')` returns `{text:'<b>hello</b>', start:3, end:8}`.
  - `buttonToJson` covers each action, the `rowsToKeyboard`/`keyboardToRows` round-trip holds, `canAddButton` is false at 8, and `deliveryEstimate(5100)` is `'about 1 h 25 min'`.
- [ ] **Step 2: Run** `yarn test --watchAll=false src/pages/campaigns` from inside `panel/`. Expected: FAIL.
- [ ] **Step 3: Implement** the three modules.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(panel): campaign html, keyboard and format helpers`

### Task 8: Campaigns list page, route, menu

**Files:**
- Create: `panel/src/pages/campaigns/index.js`, `columns.js`
- Modify: `components/httpService/api.js` (add `campaigns: 'campaigns'`), `routes/index.js` (add `campaigns` and `campaigns/new` inside `PrivateRoute`, the same as `notifications`), `layout/MenuConfig.js` (a "Campaigns" item after Notifications, icon `campaign`), and `pages/notifications/index.js` (the "Send Bulk" button does `navigate('/campaigns/new')`; remove the `BulkSend` import and modal). Delete `pages/notifications/bulk_send/`.

**Interfaces:**
- Consumes: `GET /campaigns/`, `POST /campaigns/{id}/cancel` (Task 5), and `segmentLabel` (Task 7).
- Produces: navigation to `/campaigns/new` with `state: { from: campaignRow }` for Duplicate, read by Task 9.

Mirror `pages/notifications/index.js` for the grid (`CustomGrid` / `grid_data`, with the `GridMobileV3` cards on mobile). It must meet spec **U10, U11 and U9**:
- Jalali date via `getDayPersian`, with Gregorian in the tooltip.
- A progress bar plus "sent / total", with failed in the error color, linking to `/notifications?campaign_id=<id>`. That page must read the param into its filter.
- A status `chip`.
- Refresh every 30 s only while a row shows `sending`.
- The empty state with a "New campaign" button.
- Cancel through the `alert/Danger` confirmation, with the exact copy "{pending} pending messages will not be sent. {sent} already delivered can't be recalled." It is hidden when pending is 0.
- A Duplicate row action.

- [ ] **Step 1: Implement** the page and the wiring above.
- [ ] **Step 2: Run** `CI=true yarn build` in `panel/`. Expected: success with no warnings.
- [ ] **Step 3: Check visually.** Run the panel against a local backend that has one campaign in each status. Look at it at 1280 px and 375 px, and check the empty state, Cancel and Duplicate navigation, and the failed-link filter.
- [ ] **Step 4: Commit** `feat(panel): campaigns list page`

### Task 9: Composer page `/campaigns/new`

**Files:**
- Create: `panel/src/pages/campaigns/new/index.js`, `Editor.js`, `Preview.js`, `ButtonBuilder.js`, `SendConfirm.js`

**Interfaces:**
- Consumes: everything in Task 7, the `POST /campaigns/preview_count`, `/test_send` and `/` routes (Task 5), `getAllServices` (enabled only) from `services/`, and `location.state.from` from Task 8.
- Produces: `POST /campaigns/` with a body matching `CampaignCreate`. The keyboard comes from `rowsToKeyboard`. On success, a toast and `navigate('/campaigns')`.

Use Formik with a Yup schema that mirrors the server limits (`limitFor`, `visibleLength`). Requirements, all from spec §12:
- **U1:** `dir="auto"` on the textarea, the preview bubble, and the button-text inputs. The bubble's text is start-aligned.
- **U2:** a `beforeunload` guard while `dirty`. The page's Back/Cancel button confirms when `dirty`. `BrowserRouter` has no `useBlocker`, so sidebar navigation isn't guarded; add a `// shortcut:` comment saying so (upgrade path: a data router).
- **U3:** two columns at `md` and up. Below `md`, `components/tabs` with Write | Preview.
- **U4:** `SendConfirm` re-fetches the count when it opens. It shows the name, `segmentLabel`, the count via `separateNum`, photo yes/no, the button count, `deliveryEstimate`, and "Not tested since your last change" when a form change has happened since the last successful test send. The primary label is `Send to ${separateNum(count)} users`.
- **U5:** the count chip shows a skeleton while loading, "Couldn't count, retry" on error, and "No users match" when zero (which disables Send). The previous value is dimmed while a debounced (~400 ms) refetch is running.
- **U6:** the test send button has a loading state. A success toast reads "Sent to the admin chat". Telegram's error text appears inline under the editor.
- **U7:** service options are labeled `name, N% off, price`, using the existing `discount_percent`/price fields or computed from price and discount. "+ Button" and "+ Row" are disabled at the limits, with a tooltip reason. Reordering uses move up/down `IconButton`s with `aria-label`s. Buttons flagged `unknown` from a duplicate show a warning to pick an action.
- **U8:** `role="toolbar"`, with an `aria-label` and a tooltip on each icon button. Ctrl/Cmd+B/I/U in the textarea. Link opens a popover that checks `isAllowedLink`. The counter turns warning at 90% and error above the limit, which disables Send. `aria-live="polite"` only on threshold changes.
- **U12:** the line "Approximate. Use Send test to see the real message." A first-name toggle between "Ali" and none. An inline error if the photo fails to load (`<img onError>`).
- **Duplicate:** prefill from `state.from`, with `name + ' (copy)'` and `keyboardToRows(keyboard)`.

- [ ] **Step 1: Implement** the page and its components.
- [ ] **Step 2: Run** `yarn test --watchAll=false` and `CI=true yarn build`. Expected: both pass.
- [ ] **Step 3: Check visually** at 1280 px and 375 px, with a Persian message that has emoji and a photo. Check:
  - The caret and punctuation behave right-to-left.
  - The preview renders bold, spoiler and links.
  - A pasted `<script>` shows as text.
  - The counter changes state near 1024 when there's a photo.
  - The confirmation shows the fresh count and the estimate.
  - Duplicate prefills everything.
- [ ] **Step 4: Run the end-to-end flow.** With a real test bot token locally: test send, then send to a segment containing one test user, see delivery, then cancel a second campaign while it is pending.
- [ ] **Step 5: Commit** `feat(panel): campaign composer with editor, preview and button builder`

### Task 10: Format, full verification, security review

- [ ] **Step 1:** Run `python -m black src tests`, then `python -m unittest discover -s tests -p "test_*.py"`. Expected: all pass.
- [ ] **Step 2:** In `panel/`, run `yarn test --watchAll=false` and `CI=true yarn build`. Expected: both pass.
- [ ] **Step 3:** Dispatch `backend-design:security-reviewer` on the branch diff. Focus it on: the campaign endpoints' auth, HTML injection through `first_name`, the panel preview sanitizer, the `edit_or_send` handler change, and mass sending (a campaign to `all` with a stray click). Fix the confirmed findings, each with a test.
- [ ] **Step 4: Commit** the fixes as `fix(campaign): address security review`.
