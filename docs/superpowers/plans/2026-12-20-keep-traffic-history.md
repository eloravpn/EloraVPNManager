# Keep Traffic History Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Traffic history survives renewal, reset and account deletion, so the Dashboard chart stays correct.

**Architecture:** `account_used_traffic` becomes a log with no foreign key: `account_id` is a plain number and each row stores `host_zone_id`. Reset and deletion stop touching it; the report filters on its own zone column.

**Tech Stack:** Python 3.9, SQLAlchemy 2.0, Alembic, PostgreSQL, `unittest` with in-memory SQLite.

**Spec:** `docs/superpowers/specs/2026-12-20-keep-traffic-history-design.md`

## Global Constraints

- Never edit committed Alembic revisions. New head follows `f1a4b7c9d2e3`.
- Tests create tables with `tables=` only.
- `reset_traffic` keeps setting the counter to 0 and deleting notifications.

## Review Focus

- A user with accounts is deleted: history stays (Task 1 test).
- An account changes zone after use: old traffic stays in the old zone (Task 1 test, Task 2 check).
- The migration runs on a table that already has rows, and downgrades with orphans (Task 2 check).
- A per-account total for an account without traffic is 0, not an error (Task 1 test).

### Task 1: History outlives resets and deletions

**Files:** Modify `src/accounts/models.py`, `src/accounts/service.py`. Create `tests/test_traffic_history.py`.

**Interfaces:** Produces `AccountUsedTraffic.account_id: int` (indexed, no FK), `.host_zone_id: int` (nullable, no FK), `.created_at` (indexed). Function signatures do not change.

- [x] Write failing tests: reset keeps rows, zeroes the counter, removes notifications; rows survive `remove_account` and `remove_user`; a row keeps zone 1 after the account moves to zone 2; `get_account_used_traffic(delta=3)` skips a 5-day-old row, `delta=0` includes it, no rows gives 0.
- [x] Run `python -m unittest tests.test_traffic_history`; expect failures.
- [x] Remove both relationships, the foreign key and both history deletes; write `host_zone_id` in `create_account_used_traffic`; filter the report on it without the join; assign the `delta` filter and use UTC like `created_at`.
- [x] Run the new tests, then the whole suite; expect OK.

### Task 2: Migration

**Files:** Create `src/migration/alembic/versions/a4d9e2c6b8f1_keep_traffic_history.py`.

- [x] Upgrade: drop `account_used_traffic_account_id_fkey`, add `host_zone_id`, fill it from `account`, index `account_id` and `created_at`. Downgrade: reverse, deleting orphan rows before restoring the key.
- [x] On a throwaway PostgreSQL: upgrade to `f1a4b7c9d2e3`, insert rows, upgrade to head, delete an account, move another, check the report with and without a zone, downgrade, upgrade again.
- [x] Commit.
