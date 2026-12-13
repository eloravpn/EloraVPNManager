# Forward Customer Info Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans.

**Goal:** Forwarding a customer's message to the bot returns one report about them.
**Spec:** `docs/superpowers/specs/2026-12-13-forward-customer-info-design.md`
**Architecture:** pure `src/users/report.py::forward_report(db, forward_from, sender_name) -> str` (HTML); the handler in `src/telegram/admin/admin_handlers.py` only calls it.

## Global Constraints
- Python 3.9, SQLAlchemy 2.0; admin check stays on `TELEGRAM_ADMIN_ID`; escape all customer text; max 10 active accounts listed.

## Review Focus
- Name with `<`/`&`; no first name; `data_limit` None or 0; hidden forward identity; more than 10 active accounts. All pinned in Task 1.

### Task 1: report
- [ ] Failing tests in `tests/test_forward_report.py` (in-memory SQLite, explicit tables)
- [ ] Implement `src/users/report.py` using `attach_user_stats` and `active_account_condition`; last purchase = newest PAID/COMPLETED order
- [ ] Tests pass

### Task 2: handler
- [ ] Register `ForwardFilter`; private chats, all content types; call `forward_report`
- [ ] Delete the now-unused `get_user_by_chat_id`, `get_user_payment_history`, `get_total_payment`, `USER_INFO`, `ACCOUNT_DETAIL`, `USER_PAYMENT_DETAILS`
- [ ] Full test suite, security review, commit
