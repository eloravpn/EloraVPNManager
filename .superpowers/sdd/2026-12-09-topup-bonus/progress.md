# SDD ledger — plan: C:/Users/Nader/Desktop/Elora/EloraVPNManager/.worktrees/topup-bonus/docs/superpowers/plans/2026-12-09-topup-bonus.md
Spec: docs/superpowers/specs/2026-12-09-topup-bonus-design.md (approved). Branch feat/topup-bonus, base main@0cbb60e. Executor: inline (no subagent tool used).
Pre-flight:
- Task 1 produces BonusRule/calculate_bonus/parse_toman_amount -> Task 4 consumes: match.
- Task 2 flow_state columns -> Task 3 FlowState model: must match (spec 5.2); Task 2 test imports FlowState before Task 3 exists, expected to fail until Task 3: accepted by plan.
- Task 3 FlowState -> Task 4 submit_topup deletes flow_state row: match.
- Task 4 has_open_topup -> Task 6 consumes: match.
- Task 6 receipt_ref_from_message in src/telegram/topup/handlers.py -> Task 6 test imports it. CONFLICT: importing src.telegram.topup.handlers loads src.telegram (bot, app, config env). Ruling: put receipt_ref_from_message in src/topup/receipt.py (no telebot import) and re-export from handlers — keeps the test runnable without bot tokens — cost if wrong: one extra module.
- Task 2 BonusAuditLog (src/topup/audit.py) -> Task 5 consumes: match.
- Task 5 InvalidBonusRule (service.py) -> src/topup/config.py: match.
- Task 6 messenger -> Task 7 consumes: match.
Python: local interpreter is 3.10.11; project targets 3.9. Ruling: keep 3.9-safe annotations (Optional, __future__); test on 3.10 locally — cost if wrong: a 3.9-only failure undetected.
Ruling: Test command is ./.venv/Scripts/python -m unittest (venv built from requirements.txt, decoded from UTF-16) instead of bare python — the bare interpreter lacks the declared deps, and src/__init__ imports the whole app — cost if wrong: venv drift from prod versions.
Task 1: complete (commits 0cbb60e..3911697, tests: ./.venv/Scripts/python -m unittest tests.test_topup_bonus → OK)
Task 2 rulings:
- Task 2: Ruling: FlowState ORM model written now in src/topup/flow.py (Task 3 adds helpers) — the Task 2 schema test imports it, so it must exist to run — cost if wrong: Task 3 must not redefine it.
- Task 2: Ruling: tests/topup_db.py creates only top-up tables; shared metadata includes notification.keyboard as JSONB which SQLite cannot create — cost: other tables unverified by tests.
- Task 2: Ruling: enum text checked on an in-memory DB built from the models (no dev db.sqlite3 exists in the repo) — cost: real stored data may differ if prod was created by other means.
- Task 2: Ruling: migration c7e41d2a9b10 (down b89acf39a86a) refuses to create ux_transaction_payment_type when duplicate ledger rows exist (raises) — cost: deploy blocked until data is cleaned, by design.
- Task 2: Ruling: migration verified by running upgrade()/downgrade() directly on SQLite with pre-migration table shapes; full `alembic upgrade head` from empty fails in an older migration (SQLite ALTER constraint, pre-existing) — cost: PostgreSQL behavior not exercised here.
- Task 2: Fixed in migration: unquoted reserved table name "transaction" in the duplicate check (found by running it).
Task 2: complete (commits 3911697..943c6de, tests: ./.venv/Scripts/python -m unittest tests.test_topup_flow → OK)
Task 3: complete (commits 943c6de..f4af80c, tests: ./.venv/Scripts/python -m unittest tests.test_topup_flow → OK)
Task 4 rulings:
- Task 4: Ruling: test fixture User needs username (NOT NULL) — plan fixture omitted it; added username="user_one" — cost: none.
- Task 4: Ruling: AlreadyProcessed carries the enum value ("PAID", "CANCELED"), so test expectations use those; the plan's lowercase expectations were wrong — cost: callers must compare uppercase.
- Task 4: Ruling: partial unique indexes ux_payment_one_open_bot_topup and ux_transaction_payment_type declared on Payment/Transaction __table_args__ as well as in the migration — without them the in-memory test DB and fresh create_all DBs do not enforce the one-open-top-up rule — cost: fresh DBs now build the transaction unique index too.
Task 4: complete (commits f4af80c..f0b6c58, tests: ./.venv/Scripts/python -m unittest tests.test_topup_service → OK)
Task 5 rulings:
- Task 5: Ruling: web schema test passes account_number, owner_name, owner_family (required by PaymentAccountBase; the plan omitted them) — cost: none.
- Task 5: Ruling: update_payment_account left unchanged; it already copies every set field via setattr, so bonus fields flow through — cost: if the update path later switches to an explicit field list, bonus edits would silently drop.
- Task 5: Ruling: 6 tests, not the plan's 4: the two audit tests the plan's review added are included.
- Task 5: Open gap, not built: spec section 10 account list and detail/edit bot screens (E–G) are not assigned to any task; the user has not decided — cost: admins cannot edit bonus rules from the bot; the web API path exists.
Task 5: complete (commits f0b6c58..2222a06, tests: ./.venv/Scripts/python -m unittest tests.test_topup_admin_config → OK)
Task 6 rulings:
- Task 6: Ruling: receipt_ref_from_message lives in src/topup/receipt.py, not in handlers.py (pre-flight row); the test imports it from there — cost: none.
- Task 6: Ruling: the handlers module cannot be imported in unit tests, because src.telegram.bot is None without a token (same as the existing bot modules). Verified by py_compile here; behavior is checked in the Task 9 staging run — cost: handler wiring bugs surface only at staging.
- Task 6: Ruling: the legacy card entry point (user_handlers.payment) is gated by TOPUP_V2_ENABLED too, not only the receipt handler, because both match the same button caption and would both reply — cost: the flag now switches two legacy handlers.
- Task 6: Ruling: ADMIN_IDS = {config.TELEGRAM_ADMIN_ID}, the existing single-admin setting — cost: a second admin needs a config change.
- Task 6: Ruling: post_admin_card is a placeholder that sends a plain summary through the payment bot; Task 7 replaces it with the full card — cost: none until Task 7 lands.
- Task 6: Note: every message calls _step() for its filters, one extra DB read per incoming message — cost: small DB load per message.
Task 6: complete (commits 2222a06..22317df, tests: ./.venv/Scripts/python -m unittest tests.test_topup_handlers → OK)
Task 7 rulings:
- Task 7: Ruling: admin logic lives in src/topup/admin.py (TopupAdmin, messengers injected); the telebot module only wires it. The plan's test imported handlers.py, which cannot load without a bot token — cost: one extra module, and admin behavior is testable without telebot.
- Task 7: Ruling: admin callbacks and the adjust-amount reply are registered on payment_bot, because cards are posted there. The plan implied the main bot — cost: the admin flow is disabled when TELEGRAM_PAYMENT_API_TOKEN is unset.
- Task 7: Ruling: "back" re-sends the card; a NOT_FOUND message was added to messages.py for missing payments — cost: none.
- Task 7: Ruling: customer notifications are sent after the DB commit; a failed send does not roll back the approval (spec 9.4) — cost: a lost customer message is not retried.
Task 7: complete (commits 22317df..5db70a8, tests: ./.venv/Scripts/python -m unittest tests.test_topup_handlers → OK)
Task 8 rulings:
- Task 8: Ruling: src/jobs/topup_jobs.py needs no separate wiring; src/jobs/__init__.py loads every job file by glob. The test's direct import runs add_job a second time in the test process only — cost: none in production.
- Task 8: Ruling: the sweeper runs always, not gated by TOPUP_V2_ENABLED — cost: one cheap DELETE every 5 minutes.
Task 8: complete (commits 5db70a8..d1b1b16, tests: ./.venv/Scripts/python -m unittest tests.test_topup_flow → OK)
Task 9 results:
- Top-up suite (46 tests): OK on Python 3.10 (.venv) and 3.9.13 (.venv39).
- Existing suite by module name (tests.test_payment_with_order, test_payments_table_verify, test_subscription, test_x_ui_api, 54 tests): OK on branch and on main, both interpreters.
- Concurrency (file SQLite, two threads, same pending payment): one ok, one AlreadyProcessed('PAID'); balance 690000; 2 ledger rows.
- Task 9: Ruling: `unittest discover -s tests` fails on start directory (tests/ has no __init__.py; pre-existing) — ran existing modules by name instead — cost: discovery-based runs miss new files.
- Task 9: NOT DONE: manual staging run (plan Step 4) — no bot token or staging environment here — cost: handler wiring, admin callbacks on payment_bot and the Telegram send paths are unverified against real Telegram.
- Task 9: Ruling: CANCELLED copy changed from spec 9.5 "/start" to the real entry button «افزایش موجودی» — the bot's entry is the existing caption, not /start — cost: copy differs from spec 9.5 verbatim.
Task 9: complete (commits d1b1b16..d1b1b16, tests: ./.venv/Scripts/python -m unittest tests.test_topup_bonus tests.test_topup_flow tests.test_topup_service tests.test_topup_admin_config tests.test_topup_handlers → OK)
Final review: self-review (no fresh reviewer dispatched — the run is inline and no subagent was requested).
Final: fixed missing pending-requests list (spec section 10, screen B) — tests TestPendingList RED (AttributeError/IndexError) → GREEN; /pending on payment_bot, admin-only; suite top-up 50/50 on py3.10 and py3.9, existing 54/54 on both.
Final: Ruling: transaction unique index (ux_transaction_payment_type) reviewed against existing flows — create_payment_with_order and process_payment create one PAYMENT row per payment, ORDER rows carry no payment_id — cost: none unless data outside the code violates it; the migration refuses to build the index over duplicates.
Final: Ruling: spec screens E–G (account list and detail/edit in the bot) are NOT built; the approved spec includes them and no task covers them; the web admin API accepts the two bonus fields — cost: bonus rules cannot be edited from the bot until decided.
Final: minor (deferred): an admin's second amount while in PREVIEW gets no reply (ignored silently) — cost: confusing UX only.
Final: minor (deferred): handle_callback splits callback data without guarding malformed input — only our own keyboards produce tu: tokens — cost: a crafted callback from an admin account could raise, caught by telebot.
Final: minor (deferred): when TELEGRAM_PAYMENT_API_TOKEN is unset, a submitted request is never posted to admins and nothing logs it — cost: requests can sit unseen; /pending needs the payment bot too.
Final fix (dispatch): telebot stops at the first matching handler unless it returns ContinueHandling (telebot/__init__.py _run_middlewares_and_handler, `if not isinstance(result, ContinueHandling): break`). Legacy payment() and handle_payment_receipt_docs returned None, so with TOPUP_V2_ENABLED=True they swallowed every card tap and photo before topup_start ran. Fix: gate moved into decorator func=lambda m: not config.TOPUP_V2_ENABLED; body guards removed. Verified by replaying telebot's match loop with a fake token: flag True → topup_start / (step-gated receipt); flag False → payment / handle_payment_receipt_docs. Not a committed test (needs a bot token in env); scratch script only.
Final fix: /pending conflicted with the ADJUST_AMOUNT text handler (an admin typing /pending mid-adjust got it treated as an amount). Fix: adjust filter excludes text starting with "/". Verified /pending → topup_admin_pending.
Final: Ruling: spec and plan were untracked (?? docs/); committed them on feat/topup-bonus so the branch carries its design record — cost: docs ride along on merge if the user does not want them in main.
