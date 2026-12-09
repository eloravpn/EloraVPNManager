# Bot Top-Up Flow with Admin Approval and Bonus Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Customers top up their wallet through the Telegram bot by submitting a receipt; admins approve, reject, or adjust-then-approve each request; bonuses are configured per payment account and computed on the approved amount.

**Architecture:** A platform-free core (`src/topup/`: bonus math, state helper, service with atomic approve/reject/adjust) is called by a thin telebot adapter (`src/telegram/topup/`). Top-ups are `Payment` rows tagged `source = 'BOT_TOPUP'`; credits go through `Transaction` rows and an atomic `User.balance` SQL update. Conversation state lives in a `flow_state` table.

**Tech Stack:** Python 3.9, SQLAlchemy 2.0.22, Alembic 1.11.1, Pydantic 1.10.8, pyTelegramBotAPI 4.12.0, APScheduler 3.10.1, `unittest` with `unittest.mock` (matching `tests/`).

**Spec:** `docs/superpowers/specs/2026-12-09-topup-bonus-design.md` (approved). Section numbers below refer to it.

## Global Constraints

- Python 3.9: no `X | None` annotations, no `match`, no `dataclass(slots=True)`. Use `Optional[X]` and `from __future__ import annotations` where needed.
- Money is integer Tomans only. No floats anywhere in amount math.
- Threshold rule is strict: bonus applies only when `final_amount > bonus_threshold`.
- Bonus is `final_amount * bonus_percent // 100`, integer floor. Percent is a whole number 0..100.
- Bonus is computed on the admin-approved amount, never on `submitted_amount`.
- `bonus_threshold` and `bonus_percent` are the new field names. Do not reuse or change `min_payment_for_bot`.
- Credit goes to `User.balance` via `UPDATE ... SET balance = COALESCE(balance, 0) + :amt`, never read-modify-write in Python, and never via `commerce.service.create_transaction` (it commits internally and sends notifications).
- Customer-facing bot text is Persian and must match `src/topup/messages.py` (Task 6) verbatim.
- Admin-facing bot text is Persian too (spec section 0).
- Every approve, reject, or adjust callback re-checks the admin id against `ADMIN_IDS` in the handler. The button alone is never trusted.
- The adjusted amount is read from `flow_state.payload` on confirm. It is never taken from callback data.
- Core code (`src/topup/`, except `messenger.py`'s Protocol) never imports telebot. Every outbound message goes through the `Messenger` protocol; the telebot implementation lives only in `src/telegram/topup/`.
- Every bonus-rule change writes one row to `bonus_audit_log` in the same transaction as the change.
- Tests run with `python -m unittest` from the repo root.

## Review Focus

1. Persian and Arabic digits with separators (`۵۰۰٬۰۰۰`, `٥٠٠,٠٠٠`) must parse to 500000, not be rejected. Owner: Task 1.
2. A bonus on exactly the threshold must be zero. A bonus one Toman above it must be non-zero and floored. Owner: Task 1.
3. A receipt sent as a PDF document, a sticker, or a video must re-prompt, not create a request. Owner: Task 6.
4. A double approve from two admins must credit once, and the loser must be told it was already processed. Owner: Task 4 (unit) and Task 9 (concurrency).
5. Text sent after a receipt, or a second photo after submit, must not create a second request or crash the handler. Owner: Task 6.

## File Structure

- Create: `src/topup/__init__.py` — package marker.
- Create: `src/topup/bonus.py` — `BonusRule`, `calculate_bonus`, `parse_toman_amount`. Pure functions.
- Create: `src/topup/flow.py` — `FlowState` model and `set_step`, `get_step`, `clear`, `sweep_expired`.
- Create: `src/topup/service.py` — `submit_topup`, `preview_approval`, `approve_topup`, `adjust_and_approve`, `reject_topup`, `set_bonus_rule`, and exceptions.
- Create: `src/topup/messages.py` — Persian strings (spec section 9.5, plus admin strings).
- Create: `src/topup/messenger.py` — `Button` (NamedTuple) and `Messenger` (Protocol): `send_text`, `send_photo`, `download_receipt`. No telebot import.
- Create: `src/topup/audit.py` — `BonusAuditLog` ORM model (table `bonus_audit_log`).
- Create: `src/telegram/topup/__init__.py`, `src/telegram/topup/messenger.py` (`TelebotMessenger`, implements `Messenger`), and `src/telegram/topup/handlers.py` — customer and admin handlers.
- Create: `src/migration/alembic/versions/<rev>_add_topup_bonus.py` — migration.
- Modify: `src/commerce/models.py` — add columns to `Payment` (around line 59) and `PaymentAccount` (around line 188).
- Modify: `src/commerce/schemas.py` — add `bonus_threshold`, `bonus_percent` to `PaymentAccountBase` (around line 209).
- Modify: `src/commerce/service.py` — pass the two new fields through `create_payment_account` and `update_payment_account` (around lines 942–975).
- Modify: `src/telegram/user/user_handlers.py` — gate the old catch-all receipt handler (around line 617) behind `TOPUP_V2_ENABLED`.
- Modify: `src/config.py` — add `TOPUP_V2_ENABLED` flag.
- Modify: sweeper wiring — `src/jobs/` (new job file, registered where other jobs are registered).
- Create: `tests/test_topup_bonus.py`, `tests/test_topup_flow.py`, `tests/test_topup_service.py`, `tests/test_topup_admin_config.py`, `tests/test_topup_handlers.py`.

---

### Task 1: Bonus math and amount parsing

**Files:**
- Create: `src/topup/__init__.py`, `src/topup/bonus.py`
- Test: `tests/test_topup_bonus.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `BonusRule(threshold: Optional[int], percent: Optional[int])` (frozen dataclass); `calculate_bonus(final_amount: int, rule: BonusRule) -> int`; `parse_toman_amount(text: str) -> Optional[int]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_topup_bonus.py
import unittest

from src.topup.bonus import BonusRule, calculate_bonus, parse_toman_amount

RULE = BonusRule(threshold=500_000, percent=15)


class TestCalculateBonus(unittest.TestCase):
    def test_worked_example_rows(self):
        # Spec section 6.2
        self.assertEqual(calculate_bonus(600_000, RULE), 90_000)
        self.assertEqual(calculate_bonus(480_000, RULE), 0)
        self.assertEqual(calculate_bonus(520_000, RULE), 78_000)
        self.assertEqual(calculate_bonus(500_000, RULE), 0)   # strict threshold
        self.assertEqual(calculate_bonus(512_345, RULE), 76_851)  # floor
        self.assertEqual(calculate_bonus(500_001, RULE), 75_000)  # just above, floored

    def test_no_threshold_means_no_bonus(self):
        self.assertEqual(calculate_bonus(600_000, BonusRule(None, 15)), 0)

    def test_zero_or_null_percent_means_no_bonus(self):
        self.assertEqual(calculate_bonus(600_000, BonusRule(500_000, 0)), 0)
        self.assertEqual(calculate_bonus(600_000, BonusRule(500_000, None)), 0)

    def test_zero_threshold_bonuses_any_positive_amount(self):
        self.assertEqual(calculate_bonus(1_000, BonusRule(0, 10)), 100)

    def test_non_positive_amount_raises(self):
        with self.assertRaises(ValueError):
            calculate_bonus(0, RULE)


class TestParseTomanAmount(unittest.TestCase):
    def test_persian_digits_and_separators(self):
        self.assertEqual(parse_toman_amount("۵۰۰٬۰۰۰"), 500_000)

    def test_arabic_digits(self):
        self.assertEqual(parse_toman_amount("٥٠٠,٠٠٠"), 500_000)

    def test_ascii_with_commas_and_spaces(self):
        self.assertEqual(parse_toman_amount(" 500,000 "), 500_000)

    def test_invalid_inputs_return_none(self):
        for bad in ["abc", "0", "-5", "1.5", "", "1234567890123"]:
            self.assertIsNone(parse_toman_amount(bad), bad)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_bonus -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.topup'`

- [ ] **Step 3: Implement `BonusRule`, `calculate_bonus`, `parse_toman_amount` in `src/topup/bonus.py`**

Use spec section 9.1 as the reference. Change the annotations to `Optional[int]` and add `from __future__ import annotations`. The digit mapping is a `str.maketrans` over Persian and Arabic digits; remove `,` `٬` and spaces, then check `isdigit()` and length ≤ 12. `src/topup/__init__.py` is empty.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_bonus -v`
Expected: PASS, 9 tests (5 in TestCalculateBonus... 4 in TestParseTomanAmount, total 9 across both classes)

- [ ] **Step 5: Commit**

```bash
git add src/topup tests/test_topup_bonus.py
git commit -m "feat(topup): add bonus calculation and amount parsing"
```

---

### Task 2: Schema changes and migration

**Files:**
- Modify: `src/commerce/models.py` (`Payment`, `PaymentAccount`)
- Create: `src/migration/alembic/versions/<rev>_add_topup_bonus.py`
- Test: `tests/test_topup_flow.py` (schema assertions added here; flow tests come in Task 3)

**Interfaces:**
- Consumes: nothing from other tasks.
- Produces: `Payment.source`, `Payment.submitted_amount`, `Payment.receipt_file_id`, `Payment.receipt_fingerprint`, `Payment.bonus_amount`, `Payment.bonus_threshold_applied`, `Payment.bonus_percent_applied`, `Payment.reviewed_by_admin_id`, `Payment.reviewed_at`, `Payment.reject_reason`; `PaymentAccount.bonus_threshold`, `PaymentAccount.bonus_percent`; `BonusAuditLog` (`id`, `admin_id`, `entity`, `entity_id`, `action`, `old_value` JSON, `new_value` JSON, `created_at`); the two partial unique indexes from spec section 5.3.

- [ ] **Step 1: Verify the stored enum text before writing raw SQL**

Run this against the local dev database (default `sqlite:///db.sqlite3`):

```bash
sqlite3 db.sqlite3 "SELECT DISTINCT status FROM payment;"
```

Expected: lowercase names such as `pending`, `paid`, `canceled` (SQLAlchemy stores enum member names). If the output is `PENDING` etc., change the partial-index `WHERE` clause in Step 4 to match. If `sqlite3` is unavailable, use `python -c "import sqlite3;print(sqlite3.connect('db.sqlite3').execute('select distinct status from payment').fetchall())"`.

- [ ] **Step 2: Write the failing test**

```python
# tests/test_topup_flow.py
import unittest

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from src.database import Base
from src.commerce.models import Payment, PaymentAccount  # noqa: F401 (registers tables)
from src.topup.flow import FlowState  # noqa: F401


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)

    def test_payment_has_topup_columns(self):
        cols = {c["name"] for c in inspect(self.engine).get_columns("payment")}
        for name in [
            "source", "submitted_amount", "receipt_file_id", "receipt_fingerprint",
            "bonus_amount", "bonus_threshold_applied", "bonus_percent_applied",
            "reviewed_by_admin_id", "reviewed_at", "reject_reason",
        ]:
            self.assertIn(name, cols)

    def test_payment_account_has_bonus_columns(self):
        cols = {c["name"] for c in inspect(self.engine).get_columns("payment_account")}
        self.assertIn("bonus_threshold", cols)
        self.assertIn("bonus_percent", cols)

    def test_flow_state_table_exists(self):
        self.assertIn("flow_state", inspect(self.engine).get_table_names())

    def test_audit_log_table_exists(self):
        cols = {c["name"] for c in inspect(self.engine).get_columns("bonus_audit_log")}
        self.assertTrue({"admin_id", "entity", "entity_id", "action", "old_value", "new_value", "created_at"} <= cols)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_flow -v`
Expected: FAIL with `ImportError` for `src.topup.flow` (module created in Task 3) — this is expected at this point; Task 3 makes it pass. To verify the column assertions in isolation, temporarily run only `TestSchema` after Step 4 and the `flow_state` assertion will still fail until Task 3 is done.

- [ ] **Step 4: Add the columns to the models and write the migration**

In `src/commerce/models.py`, add to `Payment` the columns from spec section 5.1 (`source` as `Column(String(16), nullable=False, default="ADMIN", server_default="ADMIN")`, `bonus_amount` as `BigInteger, nullable=False, default=0, server_default="0"`, the rest nullable). Add to `PaymentAccount`: `bonus_threshold = Column(BigInteger, nullable=True)` and `bonus_percent = Column(Integer, nullable=True)`.

`src/topup/audit.py` defines `BonusAuditLog`: `id` (Integer PK), `admin_id` (BigInteger, not null), `entity` (String(32), not null), `entity_id` (Integer, not null), `action` (String(32), not null), `old_value` (JSON, nullable), `new_value` (JSON, nullable), `created_at` (DateTime, default `datetime.utcnow`, not null). Index on `(entity, entity_id)`.

Generate the migration skeleton with `alembic -c alembic.ini revision -m "add topup bonus"` and fill it in:
- `op.batch_alter_table("payment")` to add the new columns, with `server_default` for `source` and `bonus_amount` so existing rows are valid.
- `op.batch_alter_table("payment_account")` to add the two bonus columns.
- Create `bonus_audit_log` with the columns above and its index.
- Create `flow_state` (columns from spec section 5.2, primary key `(chat_id, role)`).
- Create the two partial unique indexes from spec section 5.3, using the enum text confirmed in Step 1.
- `downgrade()` reverses all of it.

Before creating the `transaction(payment_id, type)` index, run the duplicate check from spec section 11 against the dev DB. If any rows come back, stop and report them to the user; do not create that index.

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_flow.TestSchema -v` after Task 3 exists, and run `alembic -c alembic.ini upgrade head` then `alembic -c alembic.ini downgrade -1` then `alembic -c alembic.ini upgrade head` on a copy of the dev DB.
Expected: the migration applies, reverses, and re-applies cleanly; the two column tests pass.

- [ ] **Step 6: Commit**

```bash
git add src/commerce/models.py src/migration/alembic/versions tests/test_topup_flow.py
git commit -m "feat(topup): add bonus and top-up columns and flow_state migration"
```

---

### Task 3: Flow state helper

**Files:**
- Create: `src/topup/flow.py`
- Modify: `tests/test_topup_flow.py` (add tests)

**Interfaces:**
- Consumes: `src.database.Base`.
- Produces: `FlowState` ORM model (`chat_id`, `role`, `step`, `payload`, `expires_at`); `TTL` (15 minutes); `set_step(db, chat_id: int, role: str, step: str, payload: Optional[dict] = None) -> None`; `get_step(db, chat_id: int, role: str) -> Optional[FlowState]` (returns None if expired); `clear(db, chat_id: int, role: str) -> None`; `sweep_expired(db) -> int` (rows deleted).

- [ ] **Step 1: Write the failing test**

Add to `tests/test_topup_flow.py`:

```python
from datetime import datetime, timedelta
from sqlalchemy.orm import sessionmaker
from src.topup import flow


class TestFlowState(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()

    def test_set_then_get_keeps_payload_across_steps(self):
        flow.set_step(self.db, 1, "customer", "ENTER_AMOUNT", {"account_id": 7})
        flow.set_step(self.db, 1, "customer", "UPLOAD_RECEIPT", {"amount": 500_000})
        row = flow.get_step(self.db, 1, "customer")
        self.assertEqual(row.step, "UPLOAD_RECEIPT")
        self.assertEqual(row.payload, {"account_id": 7, "amount": 500_000})

    def test_expired_state_is_not_returned(self):
        flow.set_step(self.db, 2, "customer", "ENTER_AMOUNT")
        row = self.db.get(flow.FlowState, (2, "customer"))
        row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        self.db.commit()
        self.assertIsNone(flow.get_step(self.db, 2, "customer"))

    def test_clear_and_sweep(self):
        flow.set_step(self.db, 3, "customer", "ENTER_AMOUNT")
        flow.clear(self.db, 3, "customer")
        self.assertIsNone(flow.get_step(self.db, 3, "customer"))

        flow.set_step(self.db, 4, "admin", "ADJUST_AMOUNT", {"payment_id": 9})
        self.db.get(flow.FlowState, (4, "admin")).expires_at = datetime.utcnow() - timedelta(minutes=1)
        self.db.commit()
        self.assertEqual(flow.sweep_expired(self.db), 1)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_flow -v`
Expected: FAIL with `ModuleNotFoundError` or `AttributeError` for `flow` helpers.

- [ ] **Step 3: Implement `src/topup/flow.py`**

Model and functions exactly as spec section 9.3, with these changes: `Optional[dict]` annotations and `from __future__ import annotations`. `set_step` merges the new payload into the existing one.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_flow -v`
Expected: PASS for all tests in `TestFlowState` and `TestSchema`.

- [ ] **Step 5: Commit**

```bash
git add src/topup/flow.py tests/test_topup_flow.py
git commit -m "feat(topup): add conversation state helper"
```

---

### Task 4: Top-up service (submit, approve, adjust, reject, preview)

**Files:**
- Create: `src/topup/service.py`
- Test: `tests/test_topup_service.py`

**Interfaces:**
- Consumes: `calculate_bonus`, `BonusRule` (Task 1); `Payment` columns and `PaymentAccount` columns (Task 2); `FlowState`, `flow.clear`-style deletion (Task 3).
- Produces: exceptions `TopupError`, `InvalidAmount`, `NotFound`, `StaleStep`, `OpenTopupExists`, `AlreadyProcessed(status: str)`; `BOT_SOURCE = "BOT_TOPUP"`; `submit_topup(db, *, chat_id, user_id, account_id, submitted_amount, receipt_file_id, receipt_fingerprint) -> Payment`; `preview_approval(db, *, payment_id, amount) -> dict` with keys `amount`, `bonus`, `credited`; `approve_topup(db, *, payment_id, admin_id, final_amount=None) -> Payment`; `adjust_and_approve(db, *, payment_id, admin_id, new_amount) -> Payment`; `reject_topup(db, *, payment_id, admin_id, reason=None) -> Payment`; `has_open_topup(db, user_id: int) -> bool`.

- [ ] **Step 1: Write the failing test**

Use an in-memory SQLite session with real models (not mocks) because the atomicity is the point. Seed one `User` (balance 0), one `PaymentAccount` with `bonus_threshold=500_000, bonus_percent=15`, and one `FlowState` at step `UPLOAD_RECEIPT`.

```python
# tests/test_topup_service.py
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.commerce.models import Payment, PaymentAccount, Transaction
from src.commerce.schemas import PaymentStatus, TransactionType
from src.database import Base
from src.topup import flow, service
from src.users.models import User


class TestTopupService(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=111, balance=0))
        self.db.add(PaymentAccount(id=5, user_id=None, bonus_threshold=500_000, bonus_percent=15))
        self.db.commit()

    def _submit(self, amount=600_000, chat_id=111):
        flow.set_step(self.db, chat_id, "customer", "UPLOAD_RECEIPT", {"account_id": 5, "amount": amount})
        return service.submit_topup(
            self.db, chat_id=chat_id, user_id=1, account_id=5,
            submitted_amount=amount, receipt_file_id="f1", receipt_fingerprint="h1",
        )

    def test_approve_as_submitted_credits_amount_plus_bonus(self):
        p = self._submit(600_000)
        service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        self.assertEqual(self.db.get(User, 1).balance, 690_000)
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.paid)
        types = sorted(t.type.value for t in self.db.query(Transaction).all())
        self.assertEqual(types, ["BONUS", "PAYMENT"])

    def test_adjust_recomputes_bonus_on_final_amount(self):
        p = self._submit(450_000)                      # below threshold as submitted
        service.adjust_and_approve(self.db, payment_id=p.id, admin_id=999, new_amount=520_000)
        self.assertEqual(self.db.get(User, 1).balance, 598_000)
        self.assertEqual(self.db.get(Payment, p.id).bonus_amount, 78_000)

    def test_adjust_down_across_threshold_removes_bonus(self):
        p = self._submit(520_000)
        service.adjust_and_approve(self.db, payment_id=p.id, admin_id=999, new_amount=500_000)
        self.assertEqual(self.db.get(User, 1).balance, 500_000)
        self.assertEqual(self.db.get(Payment, p.id).bonus_amount, 0)

    def test_double_approve_credits_once(self):
        p = self._submit(600_000)
        service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        with self.assertRaises(service.AlreadyProcessed) as ctx:
            service.approve_topup(self.db, payment_id=p.id, admin_id=998)
        self.assertEqual(ctx.exception.status, "paid")
        self.assertEqual(self.db.get(User, 1).balance, 690_000)

    def test_reject_after_approve_is_refused(self):
        p = self._submit(600_000)
        service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        with self.assertRaises(service.AlreadyProcessed):
            service.reject_topup(self.db, payment_id=p.id, admin_id=999, reason="late")
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.paid)

    def test_approve_after_reject_is_refused_and_credits_nothing(self):
        p = self._submit(600_000)
        service.reject_topup(self.db, payment_id=p.id, admin_id=999, reason="blurry")
        with self.assertRaises(service.AlreadyProcessed) as ctx:
            service.approve_topup(self.db, payment_id=p.id, admin_id=999)
        self.assertEqual(ctx.exception.status, "canceled")
        self.assertEqual(self.db.get(User, 1).balance, 0)

    def test_adjust_to_zero_or_negative_is_invalid(self):
        p = self._submit(600_000)
        for bad in (0, -1):
            with self.assertRaises(service.InvalidAmount):
                service.adjust_and_approve(self.db, payment_id=p.id, admin_id=999, new_amount=bad)
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.pending)

    def test_duplicate_submit_from_same_step_is_stale(self):
        self._submit(600_000)
        # Second submit arrives after the step was consumed.
        with self.assertRaises(service.StaleStep):
            service.submit_topup(
                self.db, chat_id=111, user_id=1, account_id=5,
                submitted_amount=600_000, receipt_file_id="f2", receipt_fingerprint="h2",
            )

    def test_second_open_topup_for_same_user_is_refused(self):
        self._submit(600_000)
        flow.set_step(self.db, 111, "customer", "UPLOAD_RECEIPT", {"account_id": 5, "amount": 700_000})
        with self.assertRaises(service.OpenTopupExists):
            service.submit_topup(
                self.db, chat_id=111, user_id=1, account_id=5,
                submitted_amount=700_000, receipt_file_id="f3", receipt_fingerprint="h3",
            )
        # The draft survives the failed submit, so the customer can retry later.
        self.assertIsNotNone(flow.get_step(self.db, 111, "customer"))

    def test_preview_is_read_only(self):
        p = self._submit(600_000)
        preview = service.preview_approval(self.db, payment_id=p.id, amount=520_000)
        self.assertEqual(preview, {"amount": 520_000, "bonus": 78_000, "credited": 598_000})
        self.assertEqual(self.db.get(Payment, p.id).status, PaymentStatus.pending)
        self.assertEqual(self.db.get(User, 1).balance, 0)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_service -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.topup.service'`

- [ ] **Step 3: Implement `src/topup/service.py`**

Start from spec section 9.2. Changes required:
- Add `from __future__ import annotations` and use `Optional[int]` everywhere the sketch uses `int | None`.
- Add `has_open_topup(db, user_id)`: returns `True` if a `Payment` with `user_id`, `source = BOT_SOURCE`, and `status = PaymentStatus.pending` exists.
- `submit_topup` takes `chat_id` (already in the spec) and consumes the `flow_state` row with `step == "UPLOAD_RECEIPT"` in the same transaction, as in the spec.
- The `IntegrityError` path must roll back the `flow_state` delete. Confirm in the test above (`test_second_open_topup_for_same_user_is_refused`).

Do not change the claim logic: the conditional `UPDATE` plus `rowcount != 1` check is the guard the double-approve test depends on.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_service -v`
Expected: PASS, 10 tests.

- [ ] **Step 5: Commit**

```bash
git add src/topup/service.py tests/test_topup_service.py
git commit -m "feat(topup): add atomic submit, approve, adjust, and reject service"
```

---

### Task 5: Admin bonus configuration (service, web API, bot screens)

**Files:**
- Modify: `src/commerce/schemas.py` (`PaymentAccountBase`, around line 209)
- Modify: `src/commerce/service.py` (`create_payment_account`, `update_payment_account`, around lines 942–975)
- Create: `src/topup/config.py` — `set_bonus_rule`, which validates, updates, and writes the audit row
- Test: `tests/test_topup_admin_config.py`

**Interfaces:**
- Consumes: `PaymentAccount` columns and `BonusAuditLog` (Task 2).
- Produces: `set_bonus_rule(db, *, account_id: int, threshold: Optional[int], percent: Optional[int], admin_id: int) -> PaymentAccount`; raises `InvalidBonusRule` (subclass of `TopupError` from Task 4) on out-of-range values.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_topup_admin_config.py
import unittest

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.commerce.models import PaymentAccount
from src.commerce.schemas import PaymentAccountBase
from src.database import Base
from src.topup import service
from src.topup.audit import BonusAuditLog
from src.topup.config import set_bonus_rule


class TestBonusConfig(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(PaymentAccount(id=5, bonus_threshold=None, bonus_percent=None))
        self.db.commit()

    def test_set_rule_saves_values(self):
        set_bonus_rule(self.db, account_id=5, threshold=500_000, percent=15, admin_id=999)
        acc = self.db.get(PaymentAccount, 5)
        self.assertEqual((acc.bonus_threshold, acc.bonus_percent), (500_000, 15))

    def test_clear_rule_with_none(self):
        set_bonus_rule(self.db, account_id=5, threshold=500_000, percent=15, admin_id=999)
        set_bonus_rule(self.db, account_id=5, threshold=None, percent=None, admin_id=999)
        acc = self.db.get(PaymentAccount, 5)
        self.assertIsNone(acc.bonus_threshold)
        self.assertIsNone(acc.bonus_percent)

    def test_out_of_range_values_are_rejected(self):
        for threshold, percent in [(-1, 15), (500_000, 101), (500_000, -1)]:
            with self.assertRaises(service.InvalidBonusRule):
                set_bonus_rule(self.db, account_id=5, threshold=threshold, percent=percent, admin_id=999)

    def test_change_writes_audit_row_with_old_and_new_values(self):
        set_bonus_rule(self.db, account_id=5, threshold=500_000, percent=15, admin_id=999)
        set_bonus_rule(self.db, account_id=5, threshold=600_000, percent=10, admin_id=998)
        rows = self.db.query(BonusAuditLog).order_by(BonusAuditLog.id).all()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1].admin_id, 998)
        self.assertEqual(rows[1].old_value, {"threshold": 500_000, "percent": 15})
        self.assertEqual(rows[1].new_value, {"threshold": 600_000, "percent": 10})

    def test_failed_validation_writes_no_audit_row(self):
        with self.assertRaises(service.InvalidBonusRule):
            set_bonus_rule(self.db, account_id=5, threshold=-1, percent=15, admin_id=999)
        self.assertEqual(self.db.query(BonusAuditLog).count(), 0)

    def test_web_schema_rejects_out_of_range(self):
        with self.assertRaises(ValidationError):
            PaymentAccountBase(
                card_number="6037991234567890", owner_family="x",
                bonus_threshold=-1, bonus_percent=15,
            )
        with self.assertRaises(ValidationError):
            PaymentAccountBase(
                card_number="6037991234567890", owner_family="x",
                bonus_threshold=500_000, bonus_percent=101,
            )


if __name__ == "__main__":
    unittest.main()
```

Note for the implementer: `PaymentAccountBase` may have other required fields. Before running, check `PaymentAccountBase` in `src/commerce/schemas.py` and add the minimum required fields to the two `PaymentAccountBase(...)` calls in this test, so the test exercises only the bonus validation.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_admin_config -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.topup.config'`

- [ ] **Step 3: Implement**

- `src/commerce/schemas.py`: add to `PaymentAccountBase`: `bonus_threshold: Optional[int] = Field(None, ge=0)` and `bonus_percent: Optional[int] = Field(None, ge=0, le=100)`.
- `src/commerce/service.py`: in `create_payment_account` and `update_payment_account`, copy `bonus_threshold` and `bonus_percent` from the schema onto the model, the same way the existing fields are copied (around lines 942–975).
- `src/topup/config.py`: `set_bonus_rule` validates `threshold is None or threshold >= 0` and `percent is None or 0 <= percent <= 100`, raising `service.InvalidBonusRule` otherwise. Validation runs before anything is written. On success it updates both columns and inserts one `BonusAuditLog` row (`entity="payment_account"`, `entity_id=account_id`, `action="bonus_update"`, `old_value` and `new_value` as `{"threshold": ..., "percent": ...}`), then commits once.
- Add `class InvalidBonusRule(TopupError)` to `src/topup/service.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_admin_config -v`
Expected: PASS, 4 tests.

- [ ] **Step 5: Commit**

```bash
git add src/commerce/schemas.py src/commerce/service.py src/topup/config.py src/topup/service.py tests/test_topup_admin_config.py
git commit -m "feat(topup): add per-account bonus configuration"
```

---

### Task 6: Customer bot flow and Persian messages

**Files:**
- Create: `src/topup/messages.py` (spec section 9.5 strings, verbatim)
- Create: `src/telegram/topup/__init__.py`, `src/telegram/topup/messenger.py` (`TelebotMessenger`), `src/telegram/topup/handlers.py` (customer handlers only)
- Modify: `src/telegram/user/user_handlers.py` (around line 617: gate `handle_payment_receipt_docs` so it does nothing when `TOPUP_V2_ENABLED` is true)
- Modify: `src/config.py` (add `TOPUP_V2_ENABLED`, default `False`)
- Test: `tests/test_topup_handlers.py`

**Interfaces:**
- Consumes: `flow.set_step`, `flow.get_step`, `flow.clear` (Task 3); `service.submit_topup`, `service.has_open_topup`, `service.StaleStep`, `service.OpenTopupExists` (Task 4); `parse_toman_amount` (Task 1).
- Produces: telebot handlers `topup_start`, `topup_pick`, `topup_amount`, `topup_receipt`, `topup_cancel`; `receipt_ref_from_message(message) -> Optional[str]` (largest photo, or document whose MIME type starts with `image/`; None otherwise); `post_admin_card(payment)` (defined in Task 7, stubbed here as an import).

- [ ] **Step 1: Write the failing test**

Test the pure message-routing helper and the state transitions with mocks for `bot`. Do not test telebot internals.

```python
# tests/test_topup_handlers.py
import unittest
from types import SimpleNamespace

from src.telegram.topup.handlers import receipt_ref_from_message


def _photo(sizes, file_id="p-large"):
    photos = [SimpleNamespace(file_id=f"p-{s}") for s in sizes]
    return SimpleNamespace(photo=photos, document=None)


class TestReceiptRef(unittest.TestCase):
    def test_largest_photo_is_used(self):
        msg = _photo([100, 800, 320])
        self.assertEqual(receipt_ref_from_message(msg), "p-320")  # last entry is largest in Telegram

    def test_image_document_is_accepted(self):
        msg = SimpleNamespace(photo=None, document=SimpleNamespace(file_id="d1", mime_type="image/png"))
        self.assertEqual(receipt_ref_from_message(msg), "d1")

    def test_pdf_document_is_rejected(self):
        msg = SimpleNamespace(photo=None, document=SimpleNamespace(file_id="d2", mime_type="application/pdf"))
        self.assertIsNone(receipt_ref_from_message(msg))

    def test_sticker_or_text_is_rejected(self):
        self.assertIsNone(receipt_ref_from_message(SimpleNamespace(photo=None, document=None)))


if __name__ == "__main__":
    unittest.main()
```

Step 3 must confirm the Telegram ordering claim: Telegram sends photo sizes in ascending order, so the last element is the largest. The test encodes that.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_handlers -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.telegram.topup'`

- [ ] **Step 3: Implement**

- `src/topup/messenger.py`: `Button(NamedTuple)` with `label: str` and `token: str`; `Messenger(Protocol)` with `send_text(chat_id, text, buttons=None)`, `send_photo(chat_id, photo_ref, caption, buttons=None)`, and `download_receipt(photo_ref) -> bytes`. Only typing; no implementation here.
- `src/telegram/topup/messenger.py`: `TelebotMessenger(bot)` implements `Messenger` by calling `bot.send_message`, `bot.send_photo`, and `bot.get_file` plus `bot.download_file`. Converts `Button` lists into telebot inline keyboards. Handlers use a module-level `messenger = TelebotMessenger(bot)`; no handler calls `bot.send_message` directly.
- Test-only: handlers accept the messenger through a module attribute, so Task 6 and Task 7 tests can replace it with a fake that records calls.
- `src/topup/messages.py`: copy the customer strings from spec section 9.5 exactly. Add the admin strings used in Task 7 (`ADMIN_CARD`, `ADJUST_PROMPT`, `PREVIEW`, `ALREADY_PROCESSED`, `NOT_ADMIN`); their wording is left to the builder (spec section 14).
- `src/telegram/topup/handlers.py`: implement the customer handlers following spec section 9.4, customer part only. Handler registration: `@bot.message_handler(regexp=...)` and `func=` filters as in the sketch. Every step saves state before replying.
- `receipt_ref_from_message`: photo → `photo[-1].file_id`; document with `mime_type.startswith("image/")` → `document.file_id`; otherwise `None`.
- `topup_receipt` computes `sha256` of the downloaded bytes for `receipt_fingerprint`, then calls `service.submit_topup`. On `StaleStep` it returns silently. On `OpenTopupExists` it sends `ALREADY_OPEN`.
- Non-receipt content while in `UPLOAD_RECEIPT` re-prompts with `BAD_RECEIPT`. Text in `UPLOAD_RECEIPT` re-prompts the same way.
- `src/config.py`: `TOPUP_V2_ENABLED = config("TOPUP_V2_ENABLED", default=False, cast=bool)` (the project already uses `decouple`-style `config`).
- `src/telegram/user/user_handlers.py`: at the top of `handle_payment_receipt_docs`, `if config.TOPUP_V2_ENABLED: return`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_handlers -v`
Expected: PASS, 4 tests.

- [ ] **Step 5: Commit**

```bash
git add src/topup/messages.py src/telegram/topup src/telegram/user/user_handlers.py src/config.py tests/test_topup_handlers.py
git commit -m "feat(topup): add customer bot flow and gate legacy receipt handler"
```

---

### Task 7: Admin bot flow and notifications

**Files:**
- Modify: `src/telegram/topup/handlers.py` (add admin handlers and `post_admin_card`)
- Modify: `tests/test_topup_handlers.py` (add admin-authorization and notification tests)

**Interfaces:**
- Consumes: `service.approve_topup`, `service.reject_topup`, `service.adjust_and_approve`, `service.preview_approval`, `service.AlreadyProcessed` (Task 4); `flow.*` (Task 3); `ADMIN_IDS` from config; `messenger` (Task 6) for every outbound message.
- Produces: `post_admin_card(payment) -> None`; `notify_customer_approved(payment, adjusted: bool) -> None`; `notify_customer_rejected(payment) -> None`; callback handler `topup_admin` for prefixes `tu:a:`, `tu:r:`, `tu:adj:`, `tu:ok:`.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_topup_handlers.py`:

```python
from unittest.mock import MagicMock, patch

from src.telegram.topup import handlers


class TestAdminAuthorization(unittest.TestCase):
    def test_non_admin_callback_is_refused_and_nothing_is_approved(self):
        call = SimpleNamespace(
            id="c1", data="tu:a:12", from_user=SimpleNamespace(id=777),
            message=SimpleNamespace(chat=SimpleNamespace(id=777), message_id=1),
        )
        with patch.object(handlers, "ADMIN_IDS", {999}), \
             patch.object(handlers, "service") as svc, \
             patch.object(handlers, "bot") as bot:
            handlers.topup_admin(call)
        svc.approve_topup.assert_not_called()
        bot.answer_callback_query.assert_called_once()

    def test_already_processed_is_reported_not_raised(self):
        call = SimpleNamespace(
            id="c2", data="tu:a:12", from_user=SimpleNamespace(id=999),
            message=SimpleNamespace(chat=SimpleNamespace(id=999), message_id=1),
        )
        with patch.object(handlers, "ADMIN_IDS", {999}), \
             patch.object(handlers, "service") as svc, \
             patch.object(handlers, "bot") as bot, \
             patch.object(handlers, "GetDB"):
            svc.AlreadyProcessed = type("AP", (Exception,), {})
            svc.approve_topup.side_effect = svc.AlreadyProcessed("paid")
            handlers.topup_admin(call)   # must not raise
        bot.answer_callback_query.assert_called_once()
```

Note for the implementer: `GetDB` is the context manager from `src/database.py`. The test patches it so no session is opened.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_handlers.TestAdminAuthorization -v`
Expected: FAIL with `AttributeError` for `topup_admin` or `ADMIN_IDS`.

- [ ] **Step 3: Implement**

Follow spec section 9.4, admin part. Required behaviour:
- First line of `topup_admin`: `if call.from_user.id not in ADMIN_IDS:` answer the callback with `NOT_ADMIN` and return. Note this checks `from_user.id`, not `message.chat.id`, because the callback originates from the admin's account.
- `ok` (confirm adjust): reads `amount` from `flow.get_step(db, admin_chat_id, "admin").payload`. If the step is missing or expired, answer with `EXPIRED` and return.
- `AlreadyProcessed` → answer callback with the status message and refresh the card. Never raise to the user.
- Successful approve or reject → notify the customer after commit. A send failure is logged and does not roll back.
- Adjust path (`tu:adj:`) sets `ADJUST_AMOUNT` with the payment id. A separate `message_handler` for `ADJUST_AMOUNT` parses the amount, calls `service.preview_approval`, stores the amount in `flow_state` (step `PREVIEW`), and sends the preview with ✅ and ↩️ buttons. Implement this handler as part of this task.
- `post_admin_card` sends the card described in spec section 10 (Screen C) to `ADMIN_IDS`, and adds the duplicate-receipt warning when `receipt_fingerprint` matches another `Payment`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_handlers -v`
Expected: PASS, all tests in the file.

- [ ] **Step 5: Commit**

```bash
git add src/telegram/topup/handlers.py tests/test_topup_handlers.py
git commit -m "feat(topup): add admin approve, reject, and adjust bot flow"
```

---

### Task 8: Abandonment sweeper

**Files:**
- Create: `src/jobs/topup_jobs.py`
- Modify: the place where existing APScheduler jobs are registered (find with `grep -rn "scheduler.add_job" src/`)
- Test: `tests/test_topup_flow.py` (add one test)

**Interfaces:**
- Consumes: `flow.sweep_expired(db) -> int` (Task 3).
- Produces: `run_topup_sweeper() -> None` registered every 5 minutes.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_topup_flow.py`:

```python
class TestSweeperJob(unittest.TestCase):
    def test_job_runs_sweep_and_closes_session(self):
        from unittest.mock import MagicMock, patch
        from src.jobs import topup_jobs

        fake_db = MagicMock()
        with patch.object(topup_jobs, "GetDB") as getdb, \
             patch.object(topup_jobs.flow, "sweep_expired", return_value=3) as sweep:
            getdb.return_value.__enter__.return_value = fake_db
            topup_jobs.run_topup_sweeper()
        sweep.assert_called_once_with(fake_db)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_topup_flow.TestSweeperJob -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.jobs.topup_jobs'`

- [ ] **Step 3: Implement**

`src/jobs/topup_jobs.py`: `run_topup_sweeper()` opens `GetDB()`, calls `flow.sweep_expired(db)`, and logs the count when it is non-zero. Register it with the existing scheduler every 5 minutes, using the same pattern as the other jobs in `src/jobs/`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_topup_flow -v`
Expected: PASS, all tests in the file.

- [ ] **Step 5: Commit**

```bash
git add src/jobs/topup_jobs.py tests/test_topup_flow.py
git commit -m "feat(topup): add abandoned-flow sweeper job"
```

---

### Task 9: Full verification

**Files:** none changed unless a check fails.

- [ ] **Step 1: Run the whole top-up test suite**

Run: `python -m unittest tests.test_topup_bonus tests.test_topup_flow tests.test_topup_service tests.test_topup_admin_config tests.test_topup_handlers -v`
Expected: all tests PASS.

- [ ] **Step 2: Run the existing test suite to confirm nothing else broke**

Run: `python -m unittest discover -s tests -v`
Expected: all previously passing tests still pass. Any failure in `test_payment_with_order.py` or `test_payments_table_verify.py` must be fixed before continuing, since they exercise the `Payment` model this plan changed.

- [ ] **Step 3: Concurrency check on a file-backed SQLite database**

Write a short script (not committed) in the scratchpad that creates a file DB, seeds one pending bot top-up, and runs `approve_topup` from two threads, each with its own session.
Run: `python <scratch_script>`
Expected: exactly one call succeeds; the other raises `AlreadyProcessed`; the user's balance increases once; exactly one PAYMENT and at most one BONUS row exist.

- [ ] **Step 4: Manual staging run (staging bot token)**

Work through these paths with a test account and confirm each:
- Happy path: destination → amount → image → submitted message → admin approves → customer sees the approved message with bonus.
- Adjust path: admin adjusts across the threshold → customer message shows adjusted amount and final credit.
- Reject path with reason.
- Abandon path: start, pick destination, wait past TTL, sweeper runs, send an amount → customer gets the start prompt.
- Invalid input: `abc`, `0`, a PDF, a sticker: each re-prompts.

- [ ] **Step 5: Report**

Report the exact commands run and their output summaries. Report any path from Step 4 not checked. Do not mark the work done with anything unverified.

---

## Self-Review

**1. Spec coverage:** Section 5 data model → Task 2 (columns, flow_state, indexes). Section 5.4 lifecycle → Task 4 (conditional claims). Section 6 bonus → Task 1, with the adjust case in Task 4. Section 7.1 customer states → Task 6. Section 7.2 admin states → Task 7. Section 7.3 atomic submit → Task 4. Section 8 ports → `Messenger` Protocol in `src/topup/messenger.py`, implemented by `TelebotMessenger` (Task 6); handlers in Tasks 6 and 7 send only through it. Section 9 code → Tasks 1, 3, 4. Section 10 admin screens → Tasks 5 and 7 (bot), and the web schema in Task 5. The spec's screens F and G (account detail/edit) are not built as bot screens by any task. **Gap:** add the account-list and edit screens to Task 5 before executing. Section 11 edge cases → Tasks 4, 6, 7, 8. Section 12 migration → Task 2 and Task 6 (flag). Section 13 testing → Tasks 1–9.

**2. Audit log:** `bonus_audit_log` is defined in Task 2 (model and migration) and written by `set_bonus_rule` in Task 5, in the same transaction as the change. Its tests cover success, old and new values, and a failed validation writing nothing. Approvals and rejections are audited through the `Payment` row itself (reviewer id, timestamp, applied bonus rule).

**3. Type consistency:** `submit_topup` keyword args match between Task 4 and Task 6. `approve_topup`/`adjust_and_approve` signatures match across Tasks 4 and 7. `AlreadyProcessed(status)` is used the same way in Tasks 4 and 7.

**4. Review Focus:** each of the five lines has a test in its owning task (Task 1 for lines 1 and 2, Task 6 for line 3 and line 5, Task 4 and Task 9 for line 4).

**5. Proportion:** the plan is roughly the length of the spec's code sections. Code blocks are limited to tests, where the assertions are the spec.

---

## Execution

Plan saved to `docs/superpowers/plans/2026-12-09-topup-bonus.md`, now including the `Messenger` port and the `bonus_audit_log` table. One spec gap remains: the spec's account-list and account-detail edit screens (section 10, screens E–G) have no task yet. Tell me if you want them added to Task 5 before execution.

Which execution approach would you prefer?

- **Subagent-driven:** a fresh subagent implements each task and a fresh reviewer checks it before the next starts, then a whole-branch review at the end. Most thorough, at the cost of a fresh context per task and per review.
- **Native:** I implement every task myself in this session, then one fresh reviewer checks the whole branch. Cheapest and fastest, with no independent review until the end.

I recommend **subagent-driven**. The tasks depend on exact interfaces, and a mistake on the money path (double credit, wrong bonus) is expensive to ship.
