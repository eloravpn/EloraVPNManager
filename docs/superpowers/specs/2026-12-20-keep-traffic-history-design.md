# Keep traffic history after reset, renewal and account deletion (approved 2026-12-20)

**Intent:** the Dashboard traffic chart (and the bot's admin usage report) must show traffic that was really used. Today `reset_traffic` and `remove_account` delete the account's `account_used_traffic` rows, so past days shrink after every renewal, manual reset or deletion.

**Approaches**
- (A) History is a log that outlives the account: keep `account_id` as a plain number, store the zone on each row. **Picked:** totals, zone filter and active-users count all stay correct.
- (B) Null `account_id` on deletion. Keeps the foreign key, but the active-users count still drops. Same migration effort.
- (C) Soft-delete accounts. Every account query, job, bot screen and subscription link would have to skip them. Too much risk for a chart fix.

**Design**
- **Reset / renewal:** `reset_traffic` still sets `used_traffic` to 0 and deletes the account's notifications (that re-arms the 80%/95% warnings). It no longer deletes history.
- **Deletion:** `remove_account` no longer deletes history. The `Account.used_traffic_history` / `AccountUsedTraffic.account` relationships go away: nothing reads them, and their cascade would delete the rows (also when a user is deleted).
- **Zone:** new `account_used_traffic.host_zone_id`, written when traffic is recorded, from the account's zone at that moment. The report filters on it instead of joining `account`. Plain number, no foreign key, so a zone can still be deleted.
- **Per-account totals:** `get_account_used_traffic` applies its day range (today the filter is built and thrown away).
- **One new Alembic revision** after `f1a4b7c9d2e3`: drop the foreign key on `account_id`, add `host_zone_id`, fill it from each account's current zone, index `created_at` and `account_id`.
- **Downgrade** deletes the history of deleted accounts, because the old foreign key cannot hold it.

**Tests** (in-memory SQLite, written first): after a reset the history is there, the counter is 0 and the notifications are gone; history survives account and user deletion; a recorded row keeps its zone after the account moves; the per-account total respects the day range. The report groups with `date_trunc`, which SQLite lacks, so its zone filter and the migration are checked on a throwaway PostgreSQL if one is available; otherwise that is reported as not checked.

**Known limits**
- History already deleted cannot be recovered.
- Existing rows get the account's current zone; their original zone was never stored.
- "All" on an account's usage page will include earlier subscription periods.
- The table grows without limit (up to one row per active account per inbound every sync, 10 minutes by default).

**Non-goals:** cleanup or daily roll-up of old history, panel changes, changes to data limits or renewal rules.

**Deploy:** run `alembic upgrade head` before starting the new code. The migration briefly blocks traffic recording while it fills the zone and builds the indexes.
