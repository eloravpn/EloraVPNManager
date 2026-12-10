# Bulk Promotional Campaigns (segments, Telegram editor, button builder)

**Status:** Approved (2026-12-10), including the UI/UX review in section 12
**Size:** Project (full design)
**Approach:** A, a `campaign` table plus `notification.campaign_id`

---

## 0. Calls I made (check these)

- **Price-off promos use the existing per-service discount** (`Service.discount`), which every user sees. The campaign only announces it. No coupons, and no changes to order or payment code.
- **Segments are worked out on the server when you press Send.** The recipient list is fixed at that moment and is not re-checked at delivery.
- **`{first_name}` is filled in when the campaign is created**, and HTML-escaped. Each notification row stores its final text.
- **Bulk sends are approved automatically** (`approve=True`) and use `send_to_admin=False`, so the admin chat doesn't get one copy per user.
- **System notifications go first.** The sending job takes rows with `campaign_id IS NULL` before campaign rows, so a big campaign doesn't delay expiry and traffic warnings.
- **The old "Bulk send" dialog is replaced** by the new campaign dialog. The old `POST /notifications/bulk_send` endpoint stays, untouched.
- **Access:** any logged-in admin (`Admin.get_current`), the same as the existing bulk send.
- **"Buy service" on photo campaigns:** `buy_service_step_1` calls `edit_message_text`, which Telegram refuses on a photo message. The handler changes to send a new message when `call.message.content_type == "photo"`, and edits as before otherwise. On a text campaign, the purchase confirmation replaces the promo, which is the bot's normal flow.
- **Long names:** `first_name` is cut to 32 characters before escaping. If the template contains `{first_name}`, validation keeps 200 characters of headroom under the limit, so a filled-in row can't overflow `String(4096)` or the 1024 caption limit.
- **Cancel stops everything still pending:** before each send, the job re-reads the row's status and skips anything no longer `pending`.
- **Rate limits retry:** a 429 from Telegram leaves the row `pending` for the next run and ends that run. Any other error marks it `failed`.
- **Out of scope:** scheduling sends for later, click or conversion tracking, A/B tests, and per-user discounts.

## 1. Intent and why

The admin sends promotional messages to groups of users: ads, discount announcements, and other marketing. Today the bulk-send dialog needs a pasted list of user IDs (its label wrongly says "Account IDs") and a raw JSON keyboard. It also has an "Approve" box that is off by default, so messages can sit unsent forever. Nothing groups a bulk send, so there are no results to see and no way to stop one partway through.

**Success means:** the admin picks a segment, sees how many users it reaches, writes a formatted message with buy buttons, checks it with a test send, and sends it. They can then watch sent, pending, and failed counts, and cancel what hasn't gone out yet.

## 2. Goals, non-goals, anti-goals

**Goals**
- Choose recipients by segment, with a live count.
- A message editor with a Telegram formatting toolbar, a live preview, and a length counter.
- A button builder with ready-made bot actions, multiple rows, and no JSON.
- A test send to the admin chat.
- `{first_name}` personalization.
- A campaign list with per-status counts, plus Cancel.

**Non-goals:** see the out-of-scope line in section 0.

**Anti-goals** (these would make it a failure even if it technically works)
- Messages reach banned or disabled users, or users without a Telegram chat.
- "Failed" always shows 0 because errors are swallowed. This happens today, see section 6.
- A 5,000-user campaign blocks expiry and traffic notifications for an hour.
- The preview lets message HTML run as live HTML in the admin panel (XSS).
- Existing notifications that use the old flat keyboard format stop working.

## 3. Constraints

- Python 3.9, FastAPI 0.95, Pydantic v1, SQLAlchemy 2.0, Alembic. Add **one new revision** and never edit old ones.
- Panel: React 18, MUI 5, Formik + Yup, yarn. **No new rich-text dependency.**
- Telegram HTML parse mode allows only `b, i, u, s, tg-spoiler, code, pre, blockquote, a href`, and has no `<p>`/`<br>`. Limits: text messages 4096 characters, photo captions 1024, at most 8 buttons per row and 100 in total. Each button has exactly one of `url` or `callback_data`.
- `notification.message` is `String(4096)`.
- Throughput comes from the existing job: `SEND_PENDING_NOTIFICATION_LIMIT` (60) per `SEND_PENDING_NOTIFICATION_INTERVAL` (60 s). That's about 1 message per second, well under Telegram's limit. It stays as it is.
- Tests use in-memory SQLite with `tables=` (`tests/topup_db.py`). `notification.keyboard` is JSONB, which SQLite can't create (see section 9).

## 4. Approaches considered

| | A. Campaign table (picked) | B. Tag rows via `details` text |
|---|---|---|
| Schema | new `campaign` table, `notification.campaign_id` FK | none |
| Stats and cancel | group-by and update on an indexed FK | text match on `details`; same-named campaigns merge |
| History | segment, message, and sender are recorded | lost |
| Cost | one migration and a list page | smallest |

A rich-text editor library was ruled out. It would be a new dependency, and it writes `<p>`/`<br>`, which Telegram rejects. **Picked: A**, because results you can trust and a working cancel are most of the value.

## 5. Data model

New feature folder `src/campaign/` (`models.py`, `schemas.py`, `service.py`, `router.py`), wired in `src/__init__.py`.

`campaign` table:
- `id` int PK
- `name` String(128), not null
- `segment` Enum (section 7), not null
- `segment_days` int, nullable. Only used by segments that take N.
- `message` String(4096), not null. This is the template, before `{first_name}` is filled in.
- `keyboard` JSON, nullable. List of rows, see section 8.
- `photo_url` String(400), nullable
- `status` Enum `sending | completed | canceled`, default `sending`
- `total_recipients` int, not null
- `created_by` String(128). The admin username from the JWT; admins have no DB table.
- `created_at`, `modified_at`

`notification.campaign_id`: int FK → `campaign.id`, nullable, indexed. Leave it nullable with no backfill, since existing rows stay NULL.

A campaign becomes `completed` once it has no `pending` notifications left. Either work that out when reading, or have the job flip it. That choice is left to the builder.

## 6. Sending changes (`src/jobs/notification_jobs.py`, `src/telegram/utils.py`)

1. **Report failures, which today are swallowed.** `send_message_to_user` and `send_photo_to_user` catch `ApiTelegramException` and only log it. The job also marks the row `sent` *before* sending. Change the two helpers to return a result: `"ok"`, `"retry"` (429) or `"failed"`. Other callers ignore the return value. Then have `process_pending_notifications` do this:
   - Re-read the row's status first, and skip it if it is no longer `pending`.
   - Mark it `sent` on ok.
   - Leave it `pending` and stop the run on retry.
   - Mark it `failed` otherwise. Blocked bots (403) then show up as failed.
2. **Ordering:** sort `campaign_id IS NULL` first, then by `modified` ascending, so system notifications are sent first.
3. **Keyboard reader** (`KeyboardFactory.from_json_string` in `src/utils/telebot.py`): accept both formats.
   - Old: a flat list of buttons, which becomes one row.
   - New: a list of rows.
   - Read `url` and `callback_data` with `.get()`. Today both keys are required.

## 7. Segments

Every segment starts from the same base: `user.enable = true AND user.banned = false AND user.telegram_chat_id IS NOT NULL`.

An **active account** is one that is `enable = true`, has `expired_at` NULL or in the future, and has `data_limit` NULL or `used_traffic < data_limit`. A **purchase** is an `Order` with status `PAID` or `COMPLETED`.

| Segment | Rule | N |
|---|---|---|
| `all` | the base filter alone | no |
| `active` | has at least one active account | no |
| `has_balance` | `balance > 0` | no |
| `expired_recently` | has an account with `expired_at` in [now−N, now] **and** no active account | yes |
| `expiring_soon` | has an active account with `expired_at` in [now, now+N] | yes |
| `never_bought` | no purchase | no |
| `lapsed_buyers` | at least one purchase, but none in the last N days | yes |

N is an integer from 1 to 365, required only for the segments marked yes. All rules are single SQL queries with `EXISTS` subqueries, never a Python loop over users. The same function powers the count endpoint and the create endpoint.

## 8. API (`src/campaign/router.py`, all behind `Admin.get_current`)

- `POST /campaigns/preview_count` `{segment, segment_days}` → `{count}`
- `POST /campaigns/test_send` `{message, keyboard, photo_url}`: sends right away to `TELEGRAM_ADMIN_ID`, with `{first_name}` filled in as `Admin`. It returns Telegram's error text if sending fails, which is how bad HTML gets caught before a real send.
- `POST /campaigns/` `{name, segment, segment_days, message, keyboard, photo_url}`: in **one transaction**, it creates the campaign row and one notification per matching user. Each notification has `type=general`, `status=pending`, `approve=True`, `send_to_admin=False`, `level=0`, and `campaign_id` set. The message has `{first_name}` replaced with `html.escape(first_name or "")` using `str.replace`, not `.format`, because messages may contain braces. If the segment is empty it returns 400 and creates nothing.
- `GET /campaigns/?offset&limit`: a list of campaigns, newest first, each with `{sent, pending, failed, canceled}` counts from one group-by query.
- `GET /campaigns/{id}`: one campaign with its counts.
- `GET /notifications/` gains an optional `campaign_id` filter, used by the list's failed-count link (U10).
- `POST /campaigns/{id}/cancel`: sets that campaign's `pending` notifications to `canceled` and the campaign to `canceled`. Calling it twice is harmless.

**Validation (Pydantic):**
- `message` length is 1–4096 raw characters. With a photo, the visible text must be ≤ 1024 characters.
- Keyboard: a list of rows with at most 8 buttons per row and 100 in total. Each button has `text` (1–64 characters) and exactly one of `url` (`http`, `https` or `tg` scheme) or `callback_data` (≤ 64 bytes).
- `photo_url` is http(s).

Keyboard JSON stored on each notification:
```json
[[{"text": "🛒 Buy now", "callback_data": "buy_service_step_1:3:0"}],
 [{"text": "Menu", "callback_data": "main_menu:"}]]
```
`account_id=0` means a new purchase in `buy_service_step_1`. That handler gets the photo fallback described in section 0. Segment time comparisons use `datetime.utcnow()`, which matches how `expired_at` is written. Check this against `account_jobs` when building.

## 9. Panel (`panel/src/pages/campaigns/`)

- **Menu entry "Campaigns"** and a route. The list page shows name, segment, created date, total, sent, pending, failed, and status, with a Cancel action while there are pending rows. The Notifications page's bulk-send button goes to `/campaigns/new` instead of opening `BulkSend`.
- **New campaign page** at `/campaigns/new`, a full page rather than a dialog (see section 12, U2). Layout as sketched in the conversation:
  - Fields: name, segment select, N (shown only for segments that take it), and a live "→ X users" count. The count is debounced and calls `preview_count`.
  - Photo URL.
  - **Editor:** a textarea with a toolbar for B, I, U, S, spoiler, code, quote, and link. Each button wraps the selection in the matching tag; link asks for the URL. An "Insert {first_name}" button adds the placeholder. The counter shows visible characters against 4096 (or 1024 with a photo).
  - **Preview:** a chat-bubble look, with the photo on top and the buttons as rows. **Safe rendering only:** parse with `DOMParser` and rebuild only the allowed tags (and `href` on `a`, http/https/tg only). Everything else is shown as text. Never pass raw HTML to `dangerouslySetInnerHTML`.
  - **Button builder:** "+ Row", "+ Button" inside a row, and delete and move up/down for rows and buttons. Each button has a text field and an action select:
    - Open buy menu → `buy_service`
    - Buy service ▾ (choices from `getAllServices`, enabled only) → `buy_service_step_1:<id>:<account>`
    - Main menu → `main_menu:`
    - My services → `my_services:`
    - Open link → URL field
  - Actions: **Send test to me**, and **Send**. Send asks "Send to X users?" before creating.

## 10. Testing

Backend unittest, following `tests/topup_db.py`:
- Each segment rule, using fixtures that sit on the boundaries: banned, no chat id, expired exactly N days ago, data limit reached, and orders that are PAID versus OPEN.
- Create: the row count matches the preview count, `{first_name}` is escaped, and an empty segment returns 400.
- Cancel only touches `pending` rows.
- The keyboard reader handles both the flat format and the rows format.
- The job marks a row `failed` on a failed result, leaves it `pending` on retry, and skips rows canceled after they were loaded.
- The `buy_service_step_1` photo fallback sends a new message instead of editing.

`notification.keyboard` is JSONB, which SQLite can't create. Either add a test-only `@compiles(JSONB, "sqlite")` that renders it as `JSON`, or define the column as `JSON().with_variant(JSONB, "postgresql")`. The second needs no migration, because the PostgreSQL type doesn't change. The builder picks one. The new `campaign.keyboard` should use the variant form.

Panel: `CI=true yarn build` passes, plus a unit test for the preview sanitizer (`<script>`, `onerror`, and `javascript:` links are shown as text or stripped).

## 11. Left to the builder

- File and component split inside `pages/campaigns/`, styling (match the recent accounts-page redesign), and the debounce timing.
- Whether `completed` is computed when reading or stored by the job.
- The JSONB-on-SQLite approach for tests (section 10).
- Panel labels are in English (PRODUCT.md principle 4). Message content and button text are whatever the admin types, usually Persian (see U1).

## 12. UI/UX review

**Surface mode:** Operate. An admin finishing a task matters more than visual flair. Reuse the panel's existing vocabulary: `components/modal`, `tabs`, `chip`, `toast`, `alert/Danger`, `grid_data` (`GridDesktop` / `GridMobileV2/V3`), Formik fields, `separateNum`, and `getDayPersian`. No new visual language, and no new dependencies. These findings change section 9, ranked by impact. All of them are my calls.

**U1. The editor must handle right-to-left text (blocker).** Promos are written in Persian, like all the bot's own copy, but the panel is English and left-to-right. A left-to-right textarea with Persian text puts punctuation and emoji in the wrong place and makes the caret jump around.
- Put `dir="auto"` on the message textarea, the preview bubble, and every button-text field.
- Align the preview bubble's text to the start edge, so it is right-aligned for Persian.
- The toolbar still wraps the selection. Selection offsets work the same in both directions, so nothing changes there.

**U2. Don't lose a drafted campaign.** The house `Modal` closes on Escape and on its close button, with no check. Writing a promo takes minutes, so one stray key would wipe it. Make the composer a page (`/campaigns/new`).
- Use a `beforeunload` guard, plus a leave confirmation while the Formik form is dirty.
- A page also gives "Duplicate" (U9) a URL to open, and gives mobile the whole screen.

**U3. Editor and preview are side by side only on wide screens.** At `md` and up, use two columns: write, then preview. Below `md`, use `components/tabs` with **Write | Preview** above the counter, so phones (PRODUCT.md principle 3) get a full-width editor rather than two cramped columns. Segment, name, and photo stack above the editor at every width.

**U4. The Send confirmation restates everything that matters** (principle 2, "explicit before commit"). Use the `alert/Danger` pattern, and include:
- Campaign name
- Segment in plain words, e.g. "Expired in the last 30 days"
- Recipient count, **fetched again when the dialog opens** so it isn't the debounced number from earlier
- Photo yes/no
- Button count
- Estimated delivery time, worked out as `count ÷ 60` per minute and shown as "about 1 h 25 min"
- A notice when no test was sent since the last edit: "Not tested since your last change"

The primary button reads "Send to 1,284 users", not "Confirm".

**U5. States for the recipient count.** The count chip has four states:
- Loading: a skeleton chip.
- Error: "Couldn't count, retry".
- Zero: "No users match", and Send is disabled.
- Ready: "1,284 users", formatted with `separateNum`.

While N is being edited, the old number is dimmed until the new one arrives, so a stale count never looks current.

**U6. Test send gives clear feedback.**
- Success shows a toast: "Sent to the admin chat".
- A Telegram error appears inline under the editor (not only as a toast), with Telegram's text unchanged. For example, "can't parse entities" tells the admin the HTML is broken.
- The button shows a loading state and can't be double-clicked.

**U7. The button builder shows the facts the promo depends on.**
- The "Buy service ▾" options show name, price, and discount, e.g. "3-month 100GB, 20% off, 400,000". That way the admin can check that the price in the message matches what the bot will charge. Only enabled services are listed.
- Disable "+ Button" at 8 per row and "+ Row" at 100 buttons in total, with the reason in a tooltip.
- Reorder with move up/down icon buttons that have `aria-label`s ("Move row 2 up"). No drag-and-drop dependency.
- A row that becomes empty is removed.
- The preview shows rows exactly as Telegram lays them out: equal-width buttons per row.

**U8. Toolbar accessibility and speed.**
- The toolbar uses `role="toolbar"`. Every icon button has an `aria-label` and a tooltip with its shortcut.
- Ctrl/Cmd+B, I, and U work inside the textarea.
- "Link" opens a small popover with a URL field, checked for http, https, and tg.
- The counter turns to a warning color at 90% of the limit and an error color above it, and Send is disabled while over. The counter is announced through `aria-live="polite"` only when crossing those thresholds, not on every keystroke.

**U9. Duplicate a campaign.** Add a "Duplicate" row action on the campaign list. It opens `/campaigns/new` prefilled with the name plus " (copy)", the segment, N, the message, the photo, and the buttons. Repeat promos are the common case, and the campaign row already stores all of it, so this needs no backend change.

**U10. Campaign list details.**
- Show dates as Tehran time, Jalali first (`getDayPersian`), with Gregorian in the tooltip, matching the other grids.
- Show progress as a thin bar plus "sent / total", with failed shown in the error color.
- Status uses the existing `chip` component: sending, completed, or canceled.
- The failed count links to the Notifications page filtered to that campaign. This needs one small backend change: a `campaign_id` filter on `GET /notifications/`.
- While a campaign on screen is sending, refresh every 30 seconds. Otherwise refresh only on demand.
- Empty state: one line on what a campaign is, and a "New campaign" button.
- On mobile, use the `GridMobileV3` card layout, like the other pages.

**U11. Make Cancel's consequences clear.** The confirmation reads: "1,040 pending messages will not be sent. 244 already delivered can't be recalled." The Cancel action is hidden once nothing is pending.

**U12. Be honest about the preview and the name.**
- Under the bubble, show one line: "Approximate. Use Send test to see the real message."
- Show `{first_name}` as "Ali" by default, with a toggle to "no name", so the admin can see how the text reads when the name is empty ("سلام ،" vs. "سلام علی،").
- If the photo URL fails to load in the preview, show an inline error. Telegram fetches the URL itself, so a broken link would fail for every recipient.

**What I didn't flag:** visual styling (it inherits the accounts-page redesign), motion (only the standard MUI transitions), and onboarding beyond the empty state.

**Review:** this touches Telegram sending, so a security review (`backend-design:security-reviewer`) is needed before merge, per CLAUDE.md.
