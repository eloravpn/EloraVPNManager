# Invite Friends (phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let admins send every customer a personal invite message with a one-tap share button, and pay the inviter (by level) and the friend (welcome bonus) when the friend's first order completes, with all reward rules editable in the panel.

**Architecture:** A new `src/referral/` package owns a `referral` ledger table, validated settings stored in `config_settings`, and an idempotent payout function called by the existing hourly club job. The invite message is a normal `Campaign` whose per-user notifications are personalized through a new `personalize` hook on `create_campaign`. The panel gets an "Invite Friends" settings tab and a `/campaigns/invite` page.

**Tech Stack:** Python 3.9, FastAPI 0.95, Pydantic v1, SQLAlchemy 2.0, Alembic, unittest + in-memory SQLite; React 18, MUI 5, Formik + Yup, yarn.

**Spec:** `docs/superpowers/specs/2026-12-12-invite-friends-design.md`

## Global Constraints

- Python 3.9: no `match`, no `X | Y` runtime unions. Pydantic v1 (`.dict()`, `class Config`, `orm_mode`, `validator`).
- Never edit `.env` or committed Alembic revisions; the new revision has `down_revision = "a7c2e9b4d1f0"` (current single head).
- Tests use in-memory SQLite with explicit `tables=` (`tests/campaign_db.make_engine(extra_tables=...)`); never `Base.metadata.create_all()` without `tables=`.
- Reward = wallet credit via `club_service.create_score` (points × `config.CLUB_SCORE_PRICE` toman). `CLUB_SCORE_PRICE` stays in `.env`.
- Defaults: levels `[{0,5},{31,15},{81,25}]`, friend bonus 5 points, order percent 5, monthly cap 50 (0 = unlimited). Channel membership is no longer required for payout.
- Money paths: run `backend-design:security-reviewer` before merge (Task 8). Format with `python -m black src tests`. Panel: `CI=true yarn build` must pass (warnings are errors).

## Review Focus

- Payout job overlaps itself or crashes between the two credits: no friend or inviter is ever paid twice, and a retry completes the missing credit.
- Friend's order is cancelled or discounted to 0 after being counted: only orders with `total - total_discount_amount > 0` and status `completed` qualify.
- Invite template saved without `{invite_link}`, over Telegram's length limit, or with HTML in a customer's first name: rejected on save / escaped on send.
- `BOT_USER_NAME` is empty: invite campaign is refused with a clear 400, not sent with a broken link.
- Share text with Persian characters, `&`, `#` or spaces: the share URL is percent-encoded and the button still opens Telegram's share sheet.

---

### Task 1: Referral settings (validated, stored in `config_settings`)

**Files:**
- Create: `src/referral/__init__.py` (empty), `src/referral/settings.py`
- Test: `tests/test_referral_settings.py`

**Interfaces:**
- Produces:
  - `class ReferralLevel(BaseModel)`: `from_count: int`, `points: int` (both ≥ 0)
  - `class ReferralSettings(BaseModel)`: `levels: List[ReferralLevel]`, `friend_bonus: int`, `order_percent: int` (0–100), `monthly_cap: int`, `invite_message: str`, `share_text: str`, `button_label: str`
  - `def default_settings() -> ReferralSettings` (env fallbacks via `src.config_setting.utils.get_config`: `REFERRAL_SCORE_0_TO_30` etc. feed the three default levels, `REFERRAL_ORDER_SCORE_PERCENT` feeds `order_percent`)
  - `def load_settings(db: Session) -> ReferralSettings`; `def save_settings(db: Session, settings: ReferralSettings) -> None`
  - `SETTING_KEYS: Dict[str, str]` mapping field name → `config_settings` key (`REFERRAL_LEVELS`, `REFERRAL_FRIEND_BONUS`, `REFERRAL_ORDER_SCORE_PERCENT`, `REFERRAL_MONTHLY_CAP`, `INVITE_MESSAGE_TEMPLATE`, `INVITE_SHARE_TEXT`, `INVITE_BUTTON_LABEL`)

- [ ] **Step 1: Write failing tests** (`TestReferralSettings`, in-memory SQLite with `ConfigSetting.__table__` only):
  - `test_defaults_when_nothing_stored`: `load_settings(db).levels == [ReferralLevel(from_count=0,points=5), (31,15), (81,25)]`, `friend_bonus == 5`, `monthly_cap == 50`.
  - `test_save_then_load_roundtrip`: a custom 4-level settings object saved then loaded equals the original.
  - `test_levels_must_start_at_zero_and_ascend`: `ValidationError` for `[(1,5)]`, `[(0,5),(0,9)]`, `[(0,5),(10,9),(5,12)]`, and `[]`.
  - `test_invite_message_requires_link_macro`: `ValidationError` when `{invite_link}` is missing; also when `visible_length` exceeds the campaign limit (reuse `CampaignContent(message=...)` for the length check).
  - `test_corrupt_stored_value_falls_back_to_default`: store `REFERRAL_LEVELS = "not json"` via `set_setting`; `load_settings` returns the default levels, other fields intact.
- [ ] **Step 2: Run to confirm failure:** `python -m unittest tests.test_referral_settings -v` → ImportError/FAIL.
- [ ] **Step 3: Implement** `src/referral/settings.py`. Read/write per key with `config_setting.service.get_setting/set_setting` (list values are JSON-serialised by `set_setting`). Per-field fallback to the default on a missing or unparsable value. Default Persian copy for `invite_message` / `share_text` / `button_label` is yours to write: the message uses `{first_name}` and `{invite_link}` and states the friend bonus and the inviter reward in generic words (no numbers, since levels are editable).
- [ ] **Step 4: Run tests → PASS.**
- [ ] **Step 5: Commit** `feat(referral): validated referral settings stored in config_settings`.

---

### Task 2: Referral ledger model, migration, registration hook

**Files:**
- Create: `src/referral/models.py`, `src/referral/schemas.py`, `src/migration/alembic/versions/<new_rev>_add_referral_ledger.py`
- Modify: `src/telegram/utils.py` (`add_or_get_user`, new-user branch), `src/migration/alembic/env.py` only if models must be imported for autogenerate (check how `club.models` is imported)
- Test: `tests/test_referral_service.py` (registration part), `tests/referral_db.py`

**Interfaces:**
- Produces:
  - `class ReferralStatus(str, Enum)`: `pending`, `rewarded`, `legacy` (`schemas.py`)
  - `class Referral(Base)`: table `referral`; `id` PK, `inviter_id` FK `user.id` indexed, `friend_id` FK `user.id` **unique**, `status` String(16) default `"pending"`, `created_at` default `datetime.utcnow`, `rewarded_at` nullable.
  - `tests/referral_db.make_engine()` → `campaign_db.make_engine(extra_tables=[Referral.__table__, ClubScore.__table__, ClubProfile.__table__, Transaction.__table__, ConfigSetting.__table__])`
  - `def register_referral(db: Session, inviter_id: int, friend_id: int) -> Optional[Referral]` in `src/referral/service.py`: returns `None` (writes nothing) when `inviter_id == friend_id`, or a row for `friend_id` already exists; otherwise inserts `pending`.

- [ ] **Step 1: Failing tests:** `test_register_creates_pending_row`; `test_register_refuses_self_invite` (returns None, 0 rows); `test_register_is_idempotent_per_friend` (second inviter for same friend → None, still one row).
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** model, `register_referral`, and the Alembic revision: `create_table("referral", ...)` with the index/unique constraint; seed the 7 settings keys into `config_settings` from current env values **only when the key is absent** (use `ON CONFLICT DO NOTHING` semantics via a select-then-insert); backfill one row per `user` with `referral_user_id IS NOT NULL AND referral_user_id > 0 AND referral_user_id != id AND exists(user referral_user_id)`: `status='rewarded'` if a `club_score` row with `campaign_key='ReferralCampaign' AND unique_id = CAST(user.id AS VARCHAR)` exists, else `'legacy'`; downgrade drops the table (settings rows left in place). In `add_or_get_user`'s create-user branch, call `register_referral(db, referral_user.id, db_user.id)` when `referral_user` is set, wrapped so a failure is logged and never blocks user creation.
- [ ] **Step 4: Run tests → PASS.** Verify migration SQL: `alembic upgrade a7c2e9b4d1f0:head --sql` (alembic is in `.venv`) and read the output for the table, index, and backfill statements.
- [ ] **Step 5: Commit** `feat(referral): referral ledger table, migration with backfill, registration hook`.

---

### Task 3: Idempotent payout

**Files:**
- Modify: `src/referral/service.py`
- Test: `tests/test_referral_service.py`

**Interfaces:**
- Consumes: `load_settings`, `Referral`, `club_service.create_score` / `get_club_score_by_unique_id`, `config.CLUB_SCORE_PRICE`.
- Produces:
  - `def points_for(levels: List[ReferralLevel], rewarded_count: int) -> int`: points of the level with the greatest `from_count <= rewarded_count`.
  - `def pay_pending_referrals(db: Session, now: Optional[datetime] = None) -> int`: returns number of rows moved to `rewarded`.
  - `def invited_count(db, inviter_id) -> int` (pending + rewarded) and `def rewarded_count(db, inviter_id) -> int`.
  - Campaign keys: `INVITER_KEY = "ReferralInviterReward"`, `FRIEND_KEY = "ReferralFriendBonus"` (must differ from legacy `ReferralCampaign`, whose `unique_id` is a user id and would collide with referral ids).

- [ ] **Step 1: Failing tests** (users A inviter, B friend; B has a `completed` order with `total=100000, total_discount_amount=0`; `CLUB_SCORE_PRICE` patched to 1000):
  - `test_first_purchase_pays_both`: after `pay_pending_referrals`, A gets +5 points (balance +5000), B gets +5 points, row `rewarded` with `rewarded_at` set, returns 1.
  - `test_no_payout_without_completed_net_positive_order`: pending order, cancelled order, and `total == total_discount_amount` each → returns 0, row stays `pending`.
  - `test_second_run_pays_nothing_more`: run twice → balances unchanged after the first.
  - `test_retry_after_partial_failure`: pre-create only the inviter `ClubScore`; run → friend credited once, inviter not duplicated, row `rewarded`.
  - `test_levels_boundaries`: parametrised over `points_for(default_levels, n)` for n = 0→5, 30→5, 31→15, 80→15, 81→25, 100→25, 500→25. (This pins the legacy bug: 31, 81 and >100 used to pay nothing.)
  - `test_level_counts_only_rewarded_rows`: 31 `legacy` rows + 0 rewarded → inviter gets level-0 points.
  - `test_monthly_cap_skips_inviter_not_friend`: cap=2, two already `rewarded` this UTC month for A; third friend → friend bonus paid, A gets nothing, row `rewarded`. `cap=0` pays always. A row rewarded last month does not count.
  - `test_friend_bonus_zero_and_points_zero_create_no_score` (no zero-amount transaction).
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement.** Per pending row: skip if friend has no qualifying order (`Order.status == completed and Order.total - Order.total_discount_amount > 0`, via `exists`); level count is `rewarded_count(inviter)` before this row; for each of the two credits, skip if `get_club_score_by_unique_id(unique_id=str(referral.id), campaign_key=KEY)` already exists, else `create_score(...)` with a `ClubScoreCreate` (descriptions: new Persian strings in `src/messages.py`, `{full_name}` of the other party); only after both credits set `status=rewarded`, `rewarded_at=now`, `db.commit()`. One referral's exception is logged and does not stop the loop.
- [ ] **Step 4: Run tests → PASS.**
- [ ] **Step 5: Commit** `feat(referral): idempotent two-sided first-purchase payout with level and monthly cap`.

---

### Task 4: Wire payout into the club job, settings-driven order bonus

**Files:**
- Modify: `src/club/campaigns.py`, `src/messages.py`
- Test: `tests/test_referral_service.py` (add `TestClubCampaignWiring`)

**Interfaces:**
- Consumes: `pay_pending_referrals`, `load_settings`.
- Produces: `ReferralCampaign.run_campaign(db)` now only calls `pay_pending_referrals(db)` (log the count); `_calculate_score`, `_is_channel_member` and the 100-user limit are deleted. `OrderCampaign` reads `percent = load_settings(db).order_percent` once per run instead of `config.REFERRAL_ORDER_SCORE_PERCENT` (description text uses the same value).

- [ ] **Step 1: Failing tests:** `test_referral_campaign_run_pays_pending` (patch nothing; call `ReferralCampaign().run_campaign(db)` → friend/inviter credited); `test_order_campaign_uses_stored_percent` (store `REFERRAL_ORDER_SCORE_PERCENT=10` via settings; a 100000 net order credits inviter `ceil(10000/1000)=10` points).
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** the edits above. Leave `config.py` env constants in place (they remain the seed/default source).
- [ ] **Step 4: Run** `python -m unittest discover -s tests -p "test_*.py"` → all PASS.
- [ ] **Step 5: Commit** `refactor(club): referral campaign delegates to ledger payout; order bonus from settings`.

---

### Task 5: Settings API

**Files:**
- Create: `src/referral/router.py`
- Modify: `src/__init__.py` (include router with `prefix="/api"`, tag `Referral`)
- Test: `tests/test_referral_router.py`

**Interfaces:**
- Produces: `GET /api/referral/settings -> ReferralSettings`; `PUT /api/referral/settings` body `ReferralSettings` → returns saved settings. Both `Depends(Admin.get_current)`. Functions `get_referral_settings(db, admin)` and `put_referral_settings(data, db, admin)` are called directly in tests (project has no `httpx`).

- [ ] **Step 1: Failing tests:** `test_get_returns_defaults`; `test_put_then_get_roundtrip`; `test_put_invalid_levels_is_rejected` (Pydantic `ValidationError` on constructing the body with unsorted levels; nothing stored).
- [ ] **Step 2: Run → FAIL.** **Step 3: Implement.** **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** `feat(referral): settings API`.

---

### Task 6: Invite campaign backend

**Files:**
- Create: `src/campaign/invite.py`
- Modify: `src/campaign/service.py` (`create_campaign` gains `personalize`), `src/campaign/router.py`
- Test: `tests/test_campaign_invite.py`

**Interfaces:**
- Consumes: `load_settings`, `render_message`, `recipients_query`, `config.BOT_USER_NAME`.
- Produces:
  - `create_campaign(db, data: CampaignCreate, admin_username: str, personalize: Optional[Callable[[int, Optional[str]], Tuple[str, Optional[list]]]] = None) -> Campaign`: when given, each `Notification` gets `(message, keyboard)` from `personalize(user_id, first_name)`; the stored `Campaign.message`/`keyboard` stay the template. Behaviour without it is unchanged.
  - `def invite_link(bot_user_name: str, user_id: int) -> str` → `https://t.me/<name without @>?start=<user_id>`.
  - `def share_url(link: str, share_text: str) -> str` → `https://t.me/share/url?url=<quote(link)>&text=<quote(share_text)>` (percent-encoding via `urllib.parse.quote(safe="")`).
  - `def render_invite(settings: ReferralSettings, bot_user_name: str, user_id: int, first_name: Optional[str]) -> Tuple[str, list]` → message (`render_message` for `{first_name}`, then `{invite_link}` → link) and keyboard `[[{"text": button_label, "url": share_url(...)}]]`.
  - `class InviteNotConfiguredError(EloraApplicationError)`; `def create_invite_campaign(db, segment: CampaignSegment, segment_days: Optional[int], admin_username: str) -> Campaign` (name `"Invite Friends <YYYY-MM-DD>"`; raises `InviteNotConfiguredError` when `BOT_USER_NAME` is empty).
  - `POST /api/campaigns/invite` body `SegmentCountRequest` → `CampaignResponse`; 400 on `EmptySegmentError`/`InviteNotConfiguredError`, 409 on `DuplicateCampaignError` (same handling as `create`).

- [ ] **Step 1: Failing tests:**
  - `test_invite_link_strips_at_sign`: `invite_link("@elora_bot", 7) == "https://t.me/elora_bot?start=7"`.
  - `test_share_url_encodes_persian_and_specials`: text `"سلام & #vpn"` → URL contains `text=` + the percent-encoded form and no raw `&` or `#` after `text=`; `url=` value decodes back to the link.
  - `test_render_invite_personalizes`: first name `"<b>Ali"` is HTML-escaped; `{invite_link}` replaced with that user's link; keyboard has exactly one button whose url is that user's `share_url`.
  - `test_create_invite_campaign_each_user_gets_own_link`: two users in segment `all` → two notifications with different links, `Campaign.message` still contains `{invite_link}`, `total_recipients == 2`.
  - `test_missing_bot_username_refused`: patch `config.BOT_USER_NAME=""` → `InviteNotConfiguredError`, no campaign row.
  - `test_invite_twice_within_window_is_duplicate` (existing guard still applies).
  - `test_create_campaign_without_personalize_unchanged` (existing behaviour).
- [ ] **Step 2: Run → FAIL.** **Step 3: Implement** (build `CampaignCreate(name=..., segment=..., segment_days=..., message=settings.invite_message, keyboard=None)`; keyboard JSON per user comes from `personalize`). **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** `feat(campaign): invite-friends campaign with per-user link and share button`.

---

### Task 7: Bot profile text and referral count

**Files:**
- Modify: `src/telegram/utils.py` (`get_user_referral_count`), `src/telegram/user/messages.py` (`MY_PROFILE`), `src/telegram/user/user_handlers.py` (`my_profile`)
- Test: `tests/test_referral_service.py` (`test_invited_and_rewarded_counts`)

**Interfaces:**
- Consumes: `invited_count`, `rewarded_count`, `load_settings`.
- Produces: `get_user_referral_count(telegram_user)` returns `invited_count(db, db_user.id)` (still `0` on any error). `MY_PROFILE` gains `{friend_bonus}` and `{reward_points}` placeholders (the inviter's current-level points, from `points_for(levels, rewarded_count)`), replacing the channel-join sentence with "friend's first purchase earns you X points and them Y points" (Persian copy yours to write; keep the existing link line).

- [ ] **Step 1: Failing test** `test_invited_and_rewarded_counts` (1 pending + 2 rewarded → invited 3, rewarded 2). **Step 2: FAIL.** **Step 3: Implement.** **Step 4: Run full suite → PASS.**
- [ ] **Step 5: Commit** `feat(telegram): profile shows live referral rewards and ledger count`.

---

### Task 8: Panel — settings tab, invite page, route

**Files:**
- Create: `panel/src/services/referralService.js`, `panel/src/pages/settings/add_edit/InviteFriends.js`, `panel/src/pages/settings/add_edit/inviteFriendsLogic.js`, `panel/src/pages/settings/add_edit/inviteFriendsLogic.test.js`, `panel/src/pages/campaigns/invite/index.js`
- Modify: `panel/src/components/httpService/api.js` (add `referralSettings: '/referral/settings'`, `campaignInvite: '/campaigns/invite'` following the existing entries), `panel/src/pages/settings/index.js` (tab `{ id: 'invite', name: 'Invite Friends' }` + panel), `panel/src/routes/index.js` (route `campaigns/invite` next to `campaigns/new`), `panel/src/pages/campaigns/index.js` (second button "Invite Friends" → `navigate('/campaigns/invite')`)

**Interfaces:**
- Produces: `getReferralSettings()` / `saveReferralSettings(values)` in `referralService.js` (same style as `settingService.js`); `validateLevels(levels) -> string | null` and `renderInvitePreview(template, { firstName, link }) -> string` in `inviteFriendsLogic.js`.

- [ ] **Step 1: Failing Jest tests** (`inviteFriendsLogic.test.js`): `validateLevels` returns an error string for empty list, first `from_count` ≠ 0, non-ascending counts, negative/non-integer points, and `null` for the default three levels; `renderInvitePreview('سلام {first_name} {invite_link}', {firstName:'Ali', link:'L'})` → `'سلام Ali L'`.
- [ ] **Step 2: Run** `cd panel && yarn test --watchAll=false inviteFriendsLogic` → FAIL.
- [ ] **Step 3: Implement.** Settings tab: Formik form like `Telegram.js` — editable levels table (add/remove row), friend bonus, order %, monthly cap (0 = unlimited helper text), message template (multiline, helper listing `{first_name}` `{invite_link}`), share text, button label, live preview using `renderInvitePreview` and `Preview` styling from `campaigns/new/Preview.js`; save with `saveReferralSettings`, show server validation errors via `Http.error`. Invite page: segment picker + recipient count (reuse the controls and `preview_count` call from `campaigns/new`), read-only preview of the stored template, "Send test to me" via existing `/campaigns/test_send` with a sample link, and `SendConfirm` before `POST /campaigns/invite`; on success navigate to `/campaigns`. Default segment `active`.
- [ ] **Step 4: Run** `yarn test --watchAll=false` and `CI=true yarn build` → PASS. Look at both pages in the browser pane (desktop and mobile width).
- [ ] **Step 5: Commit** `feat(panel): invite friends settings tab and campaign page`.

---

### Task 9: Whole-branch verification and security review

**Files:** none new.

- [ ] **Step 1:** `python -m black src tests` then `python -m unittest discover -s tests -p "test_*.py"` → all PASS.
- [ ] **Step 2:** Run `backend-design:security-reviewer` on the diff (money, auth on new routes, template injection into HTML, share-URL building). Fix real findings with a test each.
- [ ] **Step 3:** Run `alembic upgrade head` against a scratch Postgres if one is available; otherwise state that only `--sql` output was checked.
- [ ] **Step 4: Commit** any fixes: `fix(referral): address security review`.
