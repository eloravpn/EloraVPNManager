# Invite Friends (phase 1) — design

## Intent
Turn the existing, hidden referral link into a growth loop: admins send every customer a personal invite message with a one-tap share button; a friend who joins and buys earns a welcome bonus, and the inviter earns a level-based reward. All reward rules and the invite message are editable in the panel, not `.env`.

## Goals
- Campaigns: an **Invite Friends** campaign type with its own editable message template (macros `{first_name}`, `{invite_link}`) and a per-recipient share button.
- Move referral reward settings (levels, order percent) from `.env` to panel settings (`config_settings`), read live at use time.
- Two-sided reward, both paid when the friend's **first** order completes: inviter by level, friend a welcome bonus.
- Anti-abuse: no self-invite, monthly cap on rewarded invites per inviter, one payout per friend (ledger).
- Fix the existing level bug (subset counts 31, 81 and >100 earned nothing).

## Non-goals (phase 2)
Reminder nudge to friends who joined but haven't bought, "your friend bought" alert to the inviter, stats dashboard, leaderboard. `CLUB_SCORE_PRICE` stays in `.env`.

## Anti-goals
Paying for signups that never buy. Paying the same friend twice. Reward rules that need a deploy to change.

## Approaches
- A: extend `ReferralCampaign`/`OrderCampaign` in place. Smallest, but no per-friend record, so double-payout and stats are awkward.
- B: full referral module with event-driven payout. Cleanest, ~2x work plus data migration.
- **C (chosen): A plus a `referrals` ledger table** — one row per invited friend. Keeps the polling job, gives idempotent payouts and cheap stats later.

## Design
**Ledger.** New table `referrals`: `id, inviter_id, friend_id (unique), status (pending|rewarded|legacy), created_at, rewarded_at`. A row is created when a new user is created with a referral (`telegram/utils.add_or_get_user`), refused if inviter == friend. Alembic backfill (new revision): every existing user with `referral_user_id` becomes `rewarded` if a `ReferralCampaign` score exists for them, else `legacy` (never paid, so no retroactive mass payout).

**Payout** (rewrite of `ReferralCampaign.run_campaign`, same job): for each `pending` row whose friend has a completed order with net total > 0, in one transaction: set `rewarded`, pay inviter `points(level)` and friend `friend_bonus` points via `club_service.create_score` (unique_id = referral id, so a re-run cannot double pay). Level = count of the inviter's `rewarded` rows (legacy excluded); level table picks the highest `from_count` ≤ that count. Skip the inviter payout, not the friend's, if the inviter hit the monthly cap. Channel membership is no longer required. `OrderCampaign` (percent of each later order to the inviter) stays, percent now from settings.

**Settings** (`config_settings`, read via a new helper at call time, env default as fallback; seeded by the same migration from current env values):
`REFERRAL_LEVELS` (list of `{from_count, points}`, default 0→5, 31→15, 81→25), `REFERRAL_FRIEND_BONUS` (points, default 5), `REFERRAL_ORDER_SCORE_PERCENT` (default 5), `REFERRAL_MONTHLY_CAP` (default 50, 0 = unlimited), `INVITE_MESSAGE_TEMPLATE`, `INVITE_SHARE_TEXT`, `INVITE_BUTTON_LABEL`. Validated on write: levels sorted, first `from_count` = 0, points ≥ 0 ints.

**Invite campaign.** `POST /api/campaigns/invite {segment, segment_days}` (admin auth) builds a normal `Campaign` + per-user `Notification` rows (existing sender, dup guard, cancel, counts) from the template: `{invite_link}` → `https://t.me/<BOT_USER_NAME>?start=<user_id>`, plus a one-row keyboard with the share button `https://t.me/share/url?url=<link>&text=<share text>` (URL-encoded). Recipient set uses existing segments; default segment `active`. Template macros are validated like campaign messages (length, escaping).

**Panel.** Settings → new "Invite Friends" tab (levels editor, bonus, percent, cap, template/share text/button with preview). Campaigns → "Invite Friends" button opening a page reusing the composer's segment picker, preview and send confirmation, with the message prefilled from settings.

**Bot.** "My Profile" message uses the same live settings text for the reward description; its referral count uses the ledger.

## Constraints
Python 3.9, Pydantic v1, FastAPI 0.95, SQLAlchemy 2.0, Alembic (new revision only), tests use in-memory SQLite with explicit `tables=`. Money change → security review (`backend-design:security-reviewer`).

## My calls (not yet confirmed)
Friend bonus default 5 points; monthly cap default 50; channel join no longer required for payout; legacy backfill rule above; levels counted from `rewarded` rows only; 5%-per-order bonus kept; payout still on the scheduled job (rewards lag by one job interval).

## Left to the builder
Exact Persian default copy, panel layout details, test fixtures, job interval.
