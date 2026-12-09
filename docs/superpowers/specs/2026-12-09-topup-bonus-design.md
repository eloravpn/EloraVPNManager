# Bot Top-Up Flow with Admin Approval and Configurable Bonus

**Status:** Approved (2026-12-09). Q1 resolved: one bonus rule per bank row.
**Platform:** Telegram (assumed, see Assumptions)
**Size:** Project (full design)

---

## 0. Assumptions and calls I made

- **Platform: Telegram.** You did not name one. The design keeps platform code behind a thin adapter (section 8), so other messaging bots need only that adapter rewritten.
- **Build on the existing EloraVPNManager code.** The project is Python (FastAPI, SQLAlchemy, Alembic, pyTelegramBotAPI/`telebot`, APScheduler, SQLite by default). It already has most of the money model: `Payment`, `PaymentAccount`, `Transaction` (with a `BONUS` type), and `User.balance`. This design extends those tables rather than building a parallel system.
- **Credit means the customer's wallet balance** (`User.balance`), which is what the existing service-purchase flow spends from.
- **Bonus rules live on the payment destination (`PaymentAccount`).** One rule per `PaymentAccount` row. The customer picks which number to pay into (account number or card number). See open question Q1.
- **Admin-facing UI is in Persian too.** You specified Persian for customer messages only; I extended it to the admin bot to match. Easy to change.
- **Whole-percent bonus only** (`15` means 15%). Enough for the examples; widen later if needed.
- **Bonus threshold is strict:** the bonus applies when the approved amount is **greater than** the threshold, so exactly 500,000 gets no bonus. This matches "exceeds 500,000".
- **One open top-up per customer at a time.** A second request while one is pending is refused with a message. This is also what makes double submission safe.

## 1. Intent and why

Customers pay into one of our bank accounts or cards, then need their wallet balance credited. Today, a receipt is forwarded blindly to an admin chat (`handle_payment_receipt_docs` in `src/telegram/user/user_handlers.py`). There is no stored request, no amount, no status, and no duplicate protection. The admin then sets the total by hand in the web panel.

This design makes every top-up a tracked request with an amount, a receipt, a status, and an audit trail. It also lets the admin correct the amount before approving, and computes the promotional bonus on the amount actually approved.

**Success looks like:** every top-up is credited exactly once, the customer always learns the outcome and the final credited amount, and bonus rules can be changed per account in the admin panel without a deploy.

## 2. Goals, non-goals, anti-goals

**Goals**
- Customer can start, enter an amount, upload a receipt, and see confirmation, all in the bot.
- Admin can approve, reject, or adjust-then-approve each pending request from the bot.
- Per-destination bonus (threshold + percent), editable in the admin panel.
- Bonus computed on the final approved amount.
- Exactly-once crediting, even under double taps, retried updates, and two admins acting at once.

**Non-goals**
- Automatic bank verification (no bank API). The admin checks the receipt by eye.
- Refunds or reversals of an approved top-up. That needs its own design.
- Multi-currency. Tomans only.
- Changing the existing service-purchase flow.

**Anti-goals (would make this a failure even if it works)**
- A top-up credited twice, or credited while also rejected.
- Bonus changing a past approved top-up when the admin edits a rule later.
- Money amounts stored or computed as floats.
- A customer able to alter the approved amount by tampering with button data.
- Breaking the existing manual payment flow the web admin panel uses.

## 3. Constraints (from the existing code)

- `User.balance` is updated read-modify-write in `commerce/service.py::create_transaction`, which also commits internally and sends notifications. The new code must not call it; it does its own atomic update inside the approval transaction.
- `PaymentAccount.min_payment_for_bot` already exists. It gates **which accounts a customer can see** (based on past paid total). It is **not** a bonus threshold. New fields get distinct names: `bonus_threshold` and `bonus_percent`.
- The `Payment` table already has `status`, `total`, `payment_account_id`, `verify`, and `paid_at`. Existing rows come from admin entry and order flows. Bot top-ups are tagged with a new `source` column so they can be told apart.
- SQLAlchemy `Enum` columns store member **names** by default (for example `pending`, not `PENDING`). Check the actual column values before writing any raw SQL against them.
- Pydantic is pinned to 1.10.8, so schemas use v1 style (`Field(None, ge=0)`).
- `telebot` runs the first matching message handler. The old catch-all receipt handler must be gated or removed, or it will swallow receipts meant for the new flow.
- SQLite is the default database. Partial unique indexes work on SQLite and PostgreSQL, not MySQL.

## 4. Approaches

**A. Extend the existing Payment and PaymentAccount tables, use telebot, reuse the transaction ledger (recommended).**
- Pros: reuses the ledger, reports, and web admin panel. No second source of truth. Smallest change.
- Cons: `payment` becomes a shared table with a `source` discriminator. Needs careful migration.

**B. New `topup_request` table and a new bot framework (aiogram or grammY).**
- Pros: clean separation.
- Cons: duplicates the ledger and the balance logic, adds a second bot framework, and the two sources of truth will drift. Requires rewriting the working bot.

**C. No-code (Airtable or Google Sheets with a bot connector).**
- Pros: fast to prototype.
- Cons: no transactions, so exactly-once crediting cannot be guaranteed. Rejected for money.

**Decision: A.** It is the only option that keeps one ledger and meets exactly-once crediting with the existing stack.

## 5. Data model

### 5.1 Changes to existing tables

**`payment_account`** (destination), two new nullable columns:

| Column | Type | Meaning |
|---|---|---|
| `bonus_threshold` | BIGINT NULL | Toman. Bonus applies when approved amount > threshold. NULL = no bonus. |
| `bonus_percent` | INTEGER NULL | 0–100. NULL or 0 = no bonus. |

**`payment`** (top-up request is a `Payment` row with `source = 'BOT_TOPUP'`), new columns:

| Column | Type | Meaning |
|---|---|---|
| `source` | VARCHAR(16) NOT NULL DEFAULT `'ADMIN'` | `'BOT_TOPUP'` for bot requests. |
| `submitted_amount` | BIGINT NULL | Amount the customer typed. Never changed after submission. |
| `receipt_file_id` | VARCHAR(255) NULL | Platform file reference for the receipt image. |
| `receipt_fingerprint` | VARCHAR(64) NULL, indexed | SHA-256 of receipt bytes. Detects re-used receipts. Platform-neutral. |
| `bonus_amount` | BIGINT NOT NULL DEFAULT 0 | Bonus credited for this request. |
| `bonus_threshold_applied` | BIGINT NULL | Snapshot of the rule used at approval (audit). |
| `bonus_percent_applied` | INTEGER NULL | Snapshot of the rule used at approval (audit). |
| `reviewed_by_admin_id` | BIGINT NULL | Admin who approved or rejected. |
| `reviewed_at` | DATETIME NULL | |
| `reject_reason` | VARCHAR(300) NULL | Shown to the customer on rejection. |

Existing column meanings, reused:
- `total` = **the approved cash amount** (`final_amount`). Set at approval.
- `status`: `pending` (awaiting review) → `paid` (approved and credited) or `canceled` (rejected).

**`transaction`** (existing ledger): approval writes two rows linked to the payment:
- `type = PAYMENT`, `amount = final_amount`
- `type = BONUS`, `amount = bonus_amount` (only when bonus > 0)

`User.balance` increases by `final_amount + bonus_amount`.

### 5.2 New table

**`flow_state`** (conversation state, one row per chat per role):

| Column | Type | Meaning |
|---|---|---|
| `chat_id` | BIGINT | Platform chat id. |
| `role` | VARCHAR(8) | `customer` or `admin`. |
| `step` | VARCHAR(32) | e.g. `CHOOSE_DEST`, `ENTER_AMOUNT`, `UPLOAD_RECEIPT`, `ADJUST_AMOUNT`, `PREVIEW`. |
| `payload` | JSON | Server-side data: `account_id`, `amount`, `payment_id`. |
| `expires_at` | DATETIME | Abandonment deadline. |

Primary key `(chat_id, role)`. Kept in the database, not in memory, so a restart does not lose a customer mid-flow.

### 5.3 Constraints and indexes

```sql
-- One open bot top-up per customer (SQLite / PostgreSQL).
-- Enum values are stored as member names; verify the stored text before deploying.
CREATE UNIQUE INDEX ux_payment_one_open_bot_topup
  ON payment (user_id)
  WHERE status = 'pending' AND source = 'BOT_TOPUP';

-- At most one PAYMENT and one BONUS ledger row per payment.
-- Before creating this, check existing data for duplicates (see section 11).
CREATE UNIQUE INDEX ux_transaction_payment_type
  ON transaction (payment_id, type)
  WHERE payment_id IS NOT NULL;
```

### 5.4 Status lifecycle

```
           submit (customer)
  [none] ───────────────────▶ PENDING ──── approve / adjust+approve ───▶ PAID
                                 │                                    (credited, terminal)
                                 └──────── reject ───────────────────▶ CANCELED
                                                                      (terminal)
```

- A customer who abandons the flow never creates a `Payment`. Only the `flow_state` row is deleted.
- Adjusting does **not** add a status. It is `PENDING → PAID` with `total ≠ submitted_amount`.
- `PAID` and `CANCELED` are terminal. No transition leaves them.
- Every transition is a conditional `UPDATE ... WHERE status = 'pending'`. Zero rows updated means someone already acted (section 7).

## 6. Bonus calculation

### 6.1 Rule

Let `A` = final approved amount (Tomans, integer), `T` = `bonus_threshold`, `P` = `bonus_percent`.

```
bonus = 0                 if T is NULL, or P is NULL/0, or A <= T
bonus = floor(A × P / 100) otherwise
credited = A + bonus
```

- Computed on the **final** amount, at approval time, with the rule in force at that moment.
- Integer arithmetic (`//`). No floats. Fractions of a Toman are dropped.
- The customer's submitted amount plays no part in the bonus. Only the admin-approved amount does.

### 6.2 Worked example

Destination: threshold **500,000**, bonus **15%**.

| # | Submitted | Admin action | Final `A` | `A > 500,000`? | Bonus | Credited |
|---|---|---|---|---|---|---|
| 1 | 600,000 | Approve as-is | 600,000 | yes | 600,000 × 15 / 100 = **90,000** | **690,000** |
| 2 | 480,000 | Approve as-is | 480,000 | no | **0** | **480,000** |
| 3 | 450,000 | Adjust to 520,000 | 520,000 | yes | 520,000 × 15 / 100 = **78,000** | **598,000** |
| 4 | 520,000 | Adjust to 500,000 | 500,000 | no (not strictly greater) | **0** | **500,000** |
| 5 | 512,345 | Approve as-is | 512,345 | yes | floor(76,851.75) = **76,851** | **589,196** |
| 6 | 600,000 | Approve, account has no threshold | 600,000 | — | **0** | **600,000** |

Case 3 is the one the spec calls out: the adjustment flips the bonus on. Case 4 shows the opposite: the adjustment removes it, and the customer is told so in the message.

The formulas are checked by `scratchpad` test script (section 9.1). It passes on all rows above.

### 6.3 Preview vs. commit

The admin sees a preview (bonus and credited) before confirming an adjustment. The preview is read-only. On confirm, the bonus is **recomputed** from the rule in force at that moment. If an admin changed the rule in between, the final message reflects the recomputed numbers, not the preview.

## 7. Conversation states and transitions

### 7.1 Customer

```
            /start or "شارژ حساب"
  [idle] ─────────────────────────▶ [CHOOSE_DEST]
    ▲        (open PENDING exists?  ── yes ──▶ reply "already pending", stay [idle])
    │        (no enabled accounts? ── yes ──▶ reply "no destination", stay [idle])
    │
    │  tap destination (account_id)
    │      ─────────────────────────▶ [ENTER_AMOUNT]
    │
    │  text: valid positive integer ─▶ [UPLOAD_RECEIPT]   (store amount in payload)
    │  text: anything else          ─▶ re-prompt, stay [ENTER_AMOUNT]
    │
    │  photo, or document with image/* MIME
    │      ─────────────────────────▶ SUBMIT (one DB transaction, section 7.3)
    │         ─▶ [idle], reply "submitted, tracking id #N"
    │  anything else (text, PDF...) ─▶ re-prompt, stay [UPLOAD_RECEIPT]
    │
    └── /cancel or "انصراف" (any step) ─▶ delete flow_state ─▶ [idle]
    └── expires_at passed (sweeper, every 5 min) ─▶ delete flow_state ─▶ [idle]
```

Every step saves the new step in `flow_state` before it replies. Replies are sent after the save, so a crash after save means the customer is in the right state and can resend.

### 7.2 Admin

```
  [idle] ── /admin (is admin) ──▶ [MENU]
                                    │
              ┌─────────────────────┼─────────────────────────┐
              ▼                     ▼                         ▼
     [PENDING_LIST]          [ACCOUNT_LIST]              (reports...)
        │ tap item              │ tap account
        ▼                       ▼
     [REQUEST_CARD] ◀──┐     [ACCOUNT_DETAIL] ──▶ edit threshold / percent / enabled
        │              │                          (section 10)
        ├─ ✅ Approve ──▶ approve_topup(final=None) ─▶ notify customer ─▶ card shows result
        ├─ ❌ Reject ───▶ reject_topup(reason?)    ─▶ notify customer ─▶ card shows result
        └─ ✏️ Adjust ───▶ [ADJUST_AMOUNT]  (flow_state: payment_id)
                             │ valid amount  ─▶ [PREVIEW] (flow_state: payment_id, amount)
                             │ invalid text  ─▶ re-prompt, stay
                             ▼
                          [PREVIEW]  shows final amount, bonus, credited
                             ├─ ✅ Confirm ─▶ adjust_and_approve(amount from flow_state)
                             │                ─▶ notify customer ─▶ card shows result
                             └─ ↩️ Back ───▶ [REQUEST_CARD]

  Any action on a request that is no longer PENDING:
     ─▶ AlreadyProcessed ─▶ reply "already reviewed (status)", refresh card.
```

**Rule:** the adjusted amount is kept **server-side** in `flow_state.payload`. The Confirm button carries only the payment id. A tampered callback cannot change the amount.

### 7.3 Submission, atomically

One DB transaction:
1. Delete the customer's `flow_state` row **only if** its step is `UPLOAD_RECEIPT`. If 0 rows were deleted, the request is a duplicate (double tap, retried update). Stop and do nothing.
2. Insert the `payment` row (`source = BOT_TOPUP`, `status = pending`).
3. If the partial unique index rejects the insert (customer already has an open top-up), roll back. The `flow_state` delete rolls back too, so the customer can retry after the pending one is resolved.

Duplicate receipt images are **flagged, not blocked**: if `receipt_fingerprint` matches an earlier request, the admin card shows a warning. Blocking would wrongly refuse a legitimate re-send.

## 8. Ports and adapters (for porting to other bots)

```
┌───────────────────── platform-free core ─────────────────────┐
│ bonus.py        calculate_bonus, parse_toman_amount            │
│ service.py      submit_topup, approve_topup, reject_topup,     │
│                 adjust_and_approve, preview_approval           │
│ flow.py         get_step / set_step / clear_step (flow_state)  │
│ messages.py     Persian text templates                         │
└───────────────────────────────▲──────────────────────────────┘
                                │ Messenger port
          ┌─────────────────────┴─────────────────────┐
   telegram/topup_handlers.py          (future) whatsapp_handlers.py
   (telebot: update → core call →       (same core, new adapter)
    send via telebot)
```

The `Messenger` port the core needs:

```python
class Button(NamedTuple):
    label: str        # Persian label
    token: str        # platform-neutral action, e.g. "tu:a:123" (keep under 64 bytes)

class Messenger(Protocol):
    def send_text(self, chat_id: int, text: str, buttons: list[list[Button]] | None = None) -> None: ...
    def send_photo(self, chat_id: int, photo_ref: str, caption: str, buttons=None) -> None: ...
    def download_receipt(self, photo_ref: str) -> bytes: ...   # for the fingerprint
```

Porting checklist for another platform: implement these three methods, map its incoming updates to the existing actions (`start`, `pick:<account_id>`, `amount:<text>`, `receipt:<ref>`, `admin:approve:<id>`, ...), and translate its button callbacks into the same tokens. The core and the database do not change.

## 9. Core code

Stack: Python, existing SQLAlchemy models. Code below is a design sketch that matches the project's style. It has **not** been run against the database (not built yet, per the gate). Only the bonus and parsing functions were executed (section 9.1).

### 9.1 `src/topup/bonus.py`

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class BonusRule:
    threshold: int | None   # Toman; None = no bonus
    percent: int | None     # whole percent, 0..100; None or 0 = no bonus


def calculate_bonus(final_amount: int, rule: BonusRule) -> int:
    """Bonus in whole Tomans, computed on the admin-approved amount."""
    if final_amount <= 0:
        raise ValueError("final_amount must be positive")
    if rule.threshold is None or not rule.percent:
        return 0
    if final_amount <= rule.threshold:   # strictly "exceeds"
        return 0
    return final_amount * rule.percent // 100   # floor, integers only


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_toman_amount(text: str) -> int | None:
    """Accepts Persian/Arabic digits and thousands separators. None = invalid."""
    cleaned = (
        text.translate(_DIGITS)
        .replace(",", "").replace("٬", "").replace(" ", "").strip()
    )
    if not cleaned.isdigit() or len(cleaned) > 12:
        return None
    value = int(cleaned)
    return value if value > 0 else None
```

Verified in a scratch run: all six rows of the worked example, the no-threshold and zero-percent cases, Persian digits and separators, and rejection of `abc`, `0`, `-5`, `1.5`, and empty input. Output: `all checks passed`.

### 9.2 `src/topup/service.py`

```python
from datetime import datetime

from sqlalchemy import delete, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.commerce.models import Payment, PaymentAccount, Transaction
from src.commerce.schemas import PaymentMethod, PaymentStatus, TransactionType
from src.topup.bonus import BonusRule, calculate_bonus
from src.topup.flow import FlowState
from src.users.models import User

BOT_SOURCE = "BOT_TOPUP"


class TopupError(Exception):
    pass


class InvalidAmount(TopupError):
    pass


class NotFound(TopupError):
    pass


class StaleStep(TopupError):
    """Customer step changed underneath us: duplicate or retried update."""


class OpenTopupExists(TopupError):
    pass


class AlreadyProcessed(TopupError):
    def __init__(self, status: str):
        self.status = status


def submit_topup(
    db: Session,
    *,
    chat_id: int,
    user_id: int,
    account_id: int,
    submitted_amount: int,
    receipt_file_id: str,
    receipt_fingerprint: str,
) -> Payment:
    if submitted_amount <= 0:
        raise InvalidAmount()

    consumed = db.execute(
        delete(FlowState).where(
            FlowState.chat_id == chat_id,
            FlowState.role == "customer",
            FlowState.step == "UPLOAD_RECEIPT",
        )
    ).rowcount
    if consumed != 1:
        db.rollback()
        raise StaleStep()

    payment = Payment(
        user_id=user_id,
        payment_account_id=account_id,
        method=PaymentMethod.money_order,
        source=BOT_SOURCE,
        status=PaymentStatus.pending,
        submitted_amount=submitted_amount,
        total=0,
        receipt_file_id=receipt_file_id,
        receipt_fingerprint=receipt_fingerprint,
        paid_at=datetime.utcnow(),
    )
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:   # partial unique index: one open bot top-up per user
        db.rollback()        # also restores the flow_state row
        raise OpenTopupExists()
    db.refresh(payment)
    return payment


def _load_pending(db: Session, payment_id: int) -> tuple[Payment, PaymentAccount]:
    payment = db.get(Payment, payment_id)
    if payment is None or payment.source != BOT_SOURCE:
        raise NotFound()
    if payment.status != PaymentStatus.pending:
        raise AlreadyProcessed(payment.status.value)
    account = db.get(PaymentAccount, payment.payment_account_id)
    return payment, account


def preview_approval(db: Session, *, payment_id: int, amount: int) -> dict:
    """Read-only. Shows what approving `amount` would credit."""
    if amount <= 0:
        raise InvalidAmount()
    _, account = _load_pending(db, payment_id)
    bonus = calculate_bonus(amount, BonusRule(account.bonus_threshold, account.bonus_percent))
    return {"amount": amount, "bonus": bonus, "credited": amount + bonus}


def approve_topup(
    db: Session,
    *,
    payment_id: int,
    admin_id: int,
    final_amount: int | None = None,
) -> Payment:
    """Approve and credit exactly once. final_amount=None approves as submitted."""
    payment, account = _load_pending(db, payment_id)
    amount = payment.submitted_amount if final_amount is None else final_amount
    if amount is None or amount <= 0:
        raise InvalidAmount()

    rule = BonusRule(account.bonus_threshold, account.bonus_percent)
    bonus = calculate_bonus(amount, rule)
    now = datetime.utcnow()

    # The claim: only one caller can flip pending -> paid.
    claimed = db.execute(
        update(Payment)
        .where(
            Payment.id == payment_id,
            Payment.source == BOT_SOURCE,
            Payment.status == PaymentStatus.pending,
        )
        .values(
            status=PaymentStatus.paid,
            total=amount,
            bonus_amount=bonus,
            bonus_threshold_applied=rule.threshold,
            bonus_percent_applied=rule.percent,
            reviewed_by_admin_id=admin_id,
            reviewed_at=now,
            paid_at=now,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise AlreadyProcessed(_status_of(db, payment_id))

    db.add(Transaction(
        user_id=payment.user_id, payment_id=payment_id,
        payment_account_id=payment.payment_account_id,
        amount=amount, type=TransactionType.payment,
        description=f"شارژ #{payment_id}",
    ))
    if bonus:
        db.add(Transaction(
            user_id=payment.user_id, payment_id=payment_id,
            payment_account_id=payment.payment_account_id,
            amount=bonus, type=TransactionType.bonus,
            description=f"بونس شارژ #{payment_id}",
        ))
    # Atomic balance update in SQL, not read-modify-write in Python.
    db.execute(
        update(User)
        .where(User.id == payment.user_id)
        .values(balance=func.coalesce(User.balance, 0) + amount + bonus)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    db.refresh(payment)
    return payment


def adjust_and_approve(
    db: Session, *, payment_id: int, admin_id: int, new_amount: int
) -> Payment:
    """Adjust = approve with a corrected amount. Bonus is recomputed on it."""
    if new_amount <= 0:
        raise InvalidAmount()
    return approve_topup(db, payment_id=payment_id, admin_id=admin_id, final_amount=new_amount)


def reject_topup(
    db: Session, *, payment_id: int, admin_id: int, reason: str | None = None
) -> Payment:
    claimed = db.execute(
        update(Payment)
        .where(
            Payment.id == payment_id,
            Payment.source == BOT_SOURCE,
            Payment.status == PaymentStatus.pending,
        )
        .values(
            status=PaymentStatus.canceled,
            reject_reason=reason,
            reviewed_by_admin_id=admin_id,
            reviewed_at=datetime.utcnow(),
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise AlreadyProcessed(_status_of(db, payment_id))
    db.commit()
    return db.get(Payment, payment_id)


def _status_of(db: Session, payment_id: int) -> str:
    payment = db.get(Payment, payment_id)
    return payment.status.value if payment else "NOT_FOUND"
```

**Why approval is safe against double approval:** the claim is one `UPDATE ... WHERE status = 'pending'`. Two admins (or one admin double-tapping) race on it; only one sees `rowcount == 1`. The loser rolls back before writing any ledger row, and reports `AlreadyProcessed`. The unique index on `transaction(payment_id, type)` is a second guard if someone bypasses the service.

### 9.3 `src/topup/flow.py` (state helper)

```python
from datetime import datetime, timedelta

from sqlalchemy import Column, BigInteger, DateTime, JSON, String, delete
from sqlalchemy.orm import Session

from src.database import Base

TTL = timedelta(minutes=15)


class FlowState(Base):
    __tablename__ = "flow_state"
    chat_id = Column(BigInteger, primary_key=True)
    role = Column(String(8), primary_key=True)   # "customer" | "admin"
    step = Column(String(32), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    expires_at = Column(DateTime, nullable=False)


def set_step(db: Session, chat_id: int, role: str, step: str, payload: dict | None = None) -> None:
    row = db.get(FlowState, (chat_id, role)) or FlowState(chat_id=chat_id, role=role)
    row.step = step
    row.payload = {**(row.payload or {}), **(payload or {})}
    row.expires_at = datetime.utcnow() + TTL
    db.merge(row)
    db.commit()


def get_step(db: Session, chat_id: int, role: str) -> FlowState | None:
    row = db.get(FlowState, (chat_id, role))
    if row is None or row.expires_at < datetime.utcnow():
        return None
    return row


def clear(db: Session, chat_id: int, role: str) -> None:
    db.execute(delete(FlowState).where(FlowState.chat_id == chat_id, FlowState.role == role))
    db.commit()


def sweep_expired(db: Session) -> int:
    """Run from APScheduler every 5 minutes (already a project dependency)."""
    n = db.execute(delete(FlowState).where(FlowState.expires_at < datetime.utcnow())).rowcount
    db.commit()
    return n
```

### 9.4 `src/telegram/topup/handlers.py` (adapter sketch, pyTelegramBotAPI)

```python
from telebot import types

from src.topup import flow, messages, service
from src.topup.bonus import parse_toman_amount

ADMIN_IDS = {...}   # from config; every admin callback re-checks this


@bot.message_handler(regexp="شارژ حساب", is_subscribed_user=True)
def topup_start(message):
    with GetDB() as db:
        if service.has_open_topup(db, message.from_user.id):   # helper: exists PENDING BOT_TOPUP
            return bot.send_message(message.chat.id, messages.ALREADY_OPEN)
        accounts = utils.get_available_payment_accounts(user_id=...)  # reused
        if not accounts:
            return bot.send_message(message.chat.id, messages.NO_DESTINATION)
        flow.set_step(db, message.chat.id, "customer", "CHOOSE_DEST")
    bot.send_message(message.chat.id, messages.CHOOSE_DEST,
                     reply_markup=destination_keyboard(accounts))   # callback "tu:dest:<id>"


@bot.callback_query_handler(func=lambda c: c.data.startswith("tu:dest:"))
def topup_pick(call):
    account_id = int(call.data.split(":")[2])
    with GetDB() as db:
        flow.set_step(db, call.message.chat.id, "customer", "ENTER_AMOUNT", {"account_id": account_id})
    bot.send_message(call.message.chat.id, messages.ASK_AMOUNT)


@bot.message_handler(func=lambda m: _step(m.chat.id) == "ENTER_AMOUNT")
def topup_amount(message):
    amount = parse_toman_amount(message.text or "")
    if amount is None:
        return bot.send_message(message.chat.id, messages.BAD_AMOUNT)   # re-prompt
    with GetDB() as db:
        flow.set_step(db, message.chat.id, "customer", "UPLOAD_RECEIPT", {"amount": amount})
    bot.send_message(message.chat.id, messages.ASK_RECEIPT)


@bot.message_handler(content_types=["photo", "document"],
                     func=lambda m: _step(m.chat.id) == "UPLOAD_RECEIPT")
def topup_receipt(message):
    ref = _receipt_ref(message)           # largest photo, or document if image/*
    if ref is None:
        return bot.send_message(message.chat.id, messages.BAD_RECEIPT)   # re-prompt
    data = _download(ref)
    with GetDB() as db:
        state = flow.get_step(db, message.chat.id, "customer")
        try:
            payment = service.submit_topup(
                db, chat_id=message.chat.id, user_id=..., account_id=state.payload["account_id"],
                submitted_amount=state.payload["amount"], receipt_file_id=ref,
                receipt_fingerprint=hashlib.sha256(data).hexdigest(),
            )
        except service.StaleStep:
            return                         # duplicate update: ignore silently
        except service.OpenTopupExists:
            return bot.send_message(message.chat.id, messages.ALREADY_OPEN)
    bot.send_message(message.chat.id, messages.SUBMITTED.format(id=payment.id, amount=_fa(payment.submitted_amount)))
    _post_admin_card(payment)              # sends card with ✅ ✏️ ❌ buttons


@bot.callback_query_handler(func=lambda c: c.data.startswith("tu:"))
def topup_admin(call):
    if call.message.chat.id not in ADMIN_IDS:           # never trust the button alone
        return bot.answer_callback_query(call.id, "دسترسی ندارید")
    _, action, *rest = call.data.split(":")
    payment_id = int(rest[0])
    with GetDB() as db:
        try:
            if action == "a":        # approve as submitted
                p = service.approve_topup(db, payment_id=payment_id, admin_id=call.from_user.id)
                _notify_customer_approved(p)
            elif action == "r":      # reject
                p = service.reject_topup(db, payment_id=payment_id, admin_id=call.from_user.id)
                _notify_customer_rejected(p)
            elif action == "adj":    # ask for amount, store it server-side
                flow.set_step(db, call.message.chat.id, "admin", "ADJUST_AMOUNT", {"payment_id": payment_id})
                return bot.send_message(call.message.chat.id, messages.ASK_ADJUST)
            elif action == "ok":     # confirm adjusted amount, read from flow_state, NOT callback data
                state = flow.get_step(db, call.message.chat.id, "admin")
                p = service.adjust_and_approve(db, payment_id=payment_id, admin_id=call.from_user.id,
                                               new_amount=state.payload["amount"])
                flow.clear(db, call.message.chat.id, "admin")
                _notify_customer_approved(p, adjusted=True)
        except service.AlreadyProcessed as e:
            return bot.answer_callback_query(call.id, messages.already_processed(e.status))
    _refresh_admin_card(call.message, payment_id)
```

Notes:
- `_notify_customer_*` runs **after** the commit. If Telegram fails to deliver, the approval still stands and the failure is logged. A small `outbox` table is the upgrade path if lost notifications matter. Not in this scope.
- `_step(chat_id)` is a helper returning the current `customer` step string, or `None`.
- `_fa(n)` formats numbers with thousands separators.
- The `ADJUST_AMOUNT` admin step, which accepts the typed amount and moves to `PREVIEW`, is a `message_handler` like `topup_amount` (not shown).

### 9.5 Persian customer messages (`src/topup/messages.py`)

```python
CHOOSE_DEST     = "لطفاً مقصد پرداخت را انتخاب کنید:"
NO_DESTINATION  = "در حال حاضر مقصد پرداخت فعالی وجود ندارد. لطفاً بعداً دوباره تلاش کنید."
ALREADY_OPEN    = "یک درخواست شارژ در انتظار بررسی دارید. پس از بررسی، نتیجه برای شما ارسال می‌شود."
ASK_AMOUNT      = "مبلغ پرداختی خود را به تومان وارد کنید (فقط عدد، مثال: 500000):"
BAD_AMOUNT      = "مبلغ واردشده معتبر نیست. لطفاً یک عدد صحیح و بزرگ‌تر از صفر به تومان وارد کنید."
ASK_RECEIPT     = "لطفاً تصویر رسید پرداخت را ارسال کنید."
BAD_RECEIPT     = "فقط تصویر رسید پذیرفته می‌شود. لطفاً عکس رسید پرداخت را ارسال کنید."
SUBMITTED       = "درخواست شما ثبت شد و در انتظار بررسی مدیر است.\nشماره پیگیری: {id}\nمبلغ اعلامی: {amount} تومان"
APPROVED        = ("✅ شارژ حساب شما تأیید شد.\nشماره پیگیری: {id}\nمبلغ پرداختی: {amount} تومان\n"
                   "بونس: {bonus} تومان\nاعتبار واریزشده به حساب شما: {credited} تومان")
ADJUSTED        = ("✅ درخواست شما با اصلاح مبلغ تأیید شد.\nشماره پیگیری: {id}\n"
                   "مبلغ تأییدشده: {amount} تومان (مبلغ اعلامی شما: {submitted} تومان)\n"
                   "بونس: {bonus} تومان\nاعتبار واریزشده به حساب شما: {credited} تومان")
REJECTED        = "❌ درخواست شارژ شما با شماره پیگیری {id} تأیید نشد.{reason}\nدر صورت نیاز با پشتیبانی تماس بگیرید."
REJECT_REASON   = "\nدلیل: {reason}"
CANCELLED       = "فرایند شارژ لغو شد. برای شروع دوباره «شارژ حساب» را بزنید."
EXPIRED         = "مهلت این درخواست به پایان رسیده است. لطفاً دوباره از ابتدا شروع کنید."
```

Admin-side strings are in the same style (Persian). The admin card has the amount, the bonus preview, a duplicate-receipt warning if the fingerprint matches an earlier request, and the three buttons ✅ تأیید، ✏️ اصلاح مبلغ، ❌ رد.

## 10. Admin panel configuration screens

These are the Telegram admin bot screens. The FastAPI admin API exposes the same fields on `PaymentAccountModify`, so the web panel gets the same behaviour.

**Screen A: Main menu** (`/admin`)
```
[ درخواست‌های در انتظار (3) ]   [ حساب‌های پرداخت ]   [ گزارش ]
```

**Screen B: Pending requests**
```
#123 · 500,000 تومان · ۱۴:20
#122 · 1,200,000 تومان · ۱۳:05 · ⚠️ رسید تکراری
```
Tap a row → Screen C.

**Screen C: Request card**
```
🧾 درخواست شارژ #123
👤 کاربر: <name> (<chat id>)
🏦 مقصد: <account label>
💰 مبلغ اعلامی: 450,000 تومان
🎁 بونس روی مبلغ اعلامی: 0 تومان
[ ✅ تأیید ]  [ ✏️ اصلاح مبلغ ]  [ ❌ رد ]
```

**Screen D: Adjust, with preview**
```
مبلغ نهایی تأیید را به تومان وارد کنید: 520,000
↓
مبلغ نهایی: 520,000 تومان
بونس (۱۵٪ بالای ۵۰۰,۰۰۰): 78,000 تومان
اعتبار واریزی: 598,000 تومان
[ ✅ تأیید نهایی ]  [ ↩️ بازگشت ]
```

**Screen E: Payment accounts list**
```
✅ بانک ملی · بونس ۱۵٪ بالای ۵۰۰,۰۰۰
⛔ بانک ملت · بدون بونس
```

**Screen F: Account detail and bonus settings**
```
🏦 بانک ملی — شماره حساب ...1234
وضعیت: فعال ✅                 [ تغییر وضعیت ]
آستانه بونس: 500,000 تومان    [ ویرایش ]
درصد بونس: 15٪                 [ ویرایش ]
[ حذف بونس ]  (threshold and percent → NULL)
```

**Screen G: Edit a value**
```
آستانه جدید به تومان را وارد کنید (عدد ≥ 0، یا «-» برای بدون بونس):
درصد جدید را وارد کنید (عدد صحیح بین 0 و 100):
```

**Validation** (both the bot and the web API):
- threshold: integer `≥ 0`, or none. `0` means "every amount above zero".
- percent: integer `0..100`. `0` or none = no bonus.
- Changes are saved with the old and new values in an audit log entry.
- **Rule changes apply only to approvals made after the change.** Approved top-ups keep their `bonus_threshold_applied` and `bonus_percent_applied` snapshots.

Web API change (`src/commerce/schemas.py`, `PaymentAccountBase`):
```python
bonus_threshold: Optional[int] = Field(None, ge=0)
bonus_percent: Optional[int] = Field(None, ge=0, le=100)
```

## 11. Edge cases

| Case | Behaviour |
|---|---|
| Customer double-taps a destination button | Second tap rewrites the same step with the same payload. Harmless. |
| Customer double-sends the receipt (same update retried) | First consumes `flow_state` (step `UPLOAD_RECEIPT`). Second finds 0 rows, raises `StaleStep`, and is ignored. |
| Customer starts a second top-up while one is pending | Refused with `ALREADY_OPEN`. The partial unique index is the backstop. |
| Two admins approve the same request | One wins the conditional `UPDATE`. The other gets `AlreadyProcessed`, and the card refreshes to show the result. |
| Admin approves a request that was already rejected | `AlreadyProcessed("canceled")`. Nothing credited. |
| Admin adjusts to 0 or a negative number | `InvalidAmount`. Re-prompt. Nothing changed. |
| Admin adjusts, then someone changes the rule before confirm | Confirm recomputes the bonus with the current rule. The customer message shows the real numbers. |
| Adjusted amount makes bonus disappear (case 4) | Credited = final amount. Customer message shows `بونس: 0`. |
| Non-numeric, zero, negative, decimal amount | `parse_toman_amount` returns `None`. Re-prompt. |
| Receipt is text, a sticker, a video, or a PDF | Not `image/*`: re-prompt. |
| Receipt is re-used from an earlier request | Flagged on the admin card by fingerprint. Not blocked. |
| Customer abandons midway | `flow_state` expires after 15 minutes. The sweeper deletes it. No `payment` row exists, so nothing to clean up. Customer's next message gets the start prompt. |
| Customer sends `/cancel` | Deletes `flow_state`. Replies `CANCELLED`. |
| Bot restarts mid-flow | State is in the database, so the customer continues from the saved step. |
| Telegram send fails after commit | Approval stands; error logged. Customer can see status via the bot's status command (future). Outbox is the upgrade path. |
| Destination disabled while a request is pending | Pending request still approvable. Admin decides. |

**Data check before migrating:** the `transaction(payment_id, type)` unique index will fail if existing data already has two `PAYMENT` or two `BONUS` rows for the same payment. Run a `GROUP BY` to find them first.

## 12. Migration plan

1. Alembic revision (SQLite-safe with `batch_alter_table`): add the columns in 5.1, add `flow_state`.
2. Verify the stored enum text for `payment.status` before writing the partial index.
3. Run the duplicate check for `transaction(payment_id, type)`. Fix or document any rows found.
4. Create the two partial unique indexes.
5. Ship behind a feature flag, `TOPUP_V2_ENABLED`. When off, the old receipt forwarder keeps working. When on, the new catch-all receipt handler is registered and the old one is skipped. Remove the old handler after a stable week.
6. Existing `PaymentAccount` rows get NULL bonus fields, so no bonus until an admin sets one.

## 13. Testing

- Unit tests (pytest, in-memory SQLite): bonus table (section 6.2 rows, including the strict-threshold boundary), parsing, double approve, approve-then-reject, reject-then-approve, adjust to zero, duplicate submit.
- Concurrency: two threads approving the same payment on a file-backed SQLite DB. Expect exactly one `PAID` and one ledger row set.
- Manual bot run against a staging bot token: full happy path, adjust path, reject path, abandon path, invalid input, non-image upload.

## 14. What is left to the builder

- Exact Persian admin strings beyond those shown.
- Keyboard layout details.
- Whether `ADJUST_AMOUNT` uses a `ForceReply` or a plain message.
- The `has_open_topup`, `_receipt_ref`, `_download`, and `_fa` helpers.
- Whether the status command (section 11) ships in this scope. I assumed it does not.

## 15. Open questions

**Q1 (resolved):** One bonus rule per `PaymentAccount` row. The card number and the account number of the same row share it, so the customer's choice of account vs. card does not change the bonus. Section 5 stands as written; no `payment_destination` table is needed.

---

## Decisions I made (for review)

1. Extend `payment` and `payment_account` rather than building a parallel top-up table (section 4).
2. Credit to `User.balance` via an atomic SQL update, not the existing `create_transaction` helper, which is not atomic (section 3).
3. Bonus fields are named `bonus_threshold` and `bonus_percent`. `min_payment_for_bot` is left untouched because it means something else.
4. Whole-percent bonus; strict `>` threshold; floor rounding.
5. One open bot top-up per customer.
6. Duplicate receipts flagged, not blocked.
7. Adjusted amount kept server-side; confirm callback carries only the id.
8. Admin UI in Persian too.
9. Old catch-all receipt handler gated behind `TOPUP_V2_ENABLED`, not deleted at once.
