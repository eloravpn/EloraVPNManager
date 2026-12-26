from __future__ import annotations

import logging
from typing import Callable, List, Optional

from src.commerce.models import Payment, PaymentAccount
from src.commerce.schemas import PaymentStatus
from src.topup import flow, messages, resume, service
from src.topup.access import AdminAccess
from src.topup.bonus import BonusRule, calculate_bonus, parse_toman_amount
from src.topup.messenger import Button, Messenger
from src.topup.receipt import is_pdf
from src.users.models import User

logger = logging.getLogger(__name__)
APPROVED_TOAST = "✅"
REJECTED_TOAST = "❌"


def _fmt(amount: int) -> str:
    return f"{amount:,}"


def _best_effort(action: Callable, *args) -> None:
    """Side effects after a decision is committed must not turn into a bot error."""
    try:
        action(*args)
    except Exception:
        logger.exception("top-up side effect failed after commit")


class TopupAdmin:
    """Admin decisions on top-up requests. Platform-free: messengers are injected."""

    def __init__(
        self,
        session_factory,
        access: AdminAccess,
        customer: Messenger,
        admin: Messenger,
    ):
        self._session = (
            session_factory  # callable -> context manager yielding a Session
        )
        self._access = access
        self._customer = customer
        self._admin = admin

    # ---- callbacks: button tokens tu:<action>:<payment_id> -------------------

    def handle_callback(
        self, *, user_id: int, chat_id: int, data: str, message_id: Optional[int] = None
    ) -> str:
        if not self._access.is_admin(user_id):
            return messages.NOT_ADMIN
        parts = data.split(":")
        try:
            action, payment_id = parts[1], int(parts[2])
            index = int(parts[3]) if len(parts) > 3 else None
        except (IndexError, ValueError):
            return ""
        if action == "a":
            toast = self.approve(user_id, payment_id)
            self._settle_card(chat_id, message_id, payment_id, toast)
            return toast
        if action == "r":
            return self.ask_reject_reason(
                chat_id, payment_id, card_message_id=message_id
            )
        if action in ("rp", "rn"):  # a preset reason by index, or none
            presets = messages.REJECT_PRESETS
            if action == "rp" and not (index is not None and 0 <= index < len(presets)):
                return ""
            return self.reject_with_reason(
                user_id,
                chat_id,
                payment_id,
                presets[index] if action == "rp" else None,
                message_id,
            )
        if action == "rw":
            return self.start_reject_text(chat_id, payment_id)
        if action == "adj":
            return self.start_adjust(chat_id, payment_id, card_message_id=message_id)
        if action == "ok":
            return self.confirm_adjust(
                user_id, chat_id, payment_id, preview_message_id=message_id
            )
        if action in ("back", "card"):
            return self.back_to_card(chat_id, payment_id)
        return ""

    def list_pending(self, user_id: int, chat_id: int) -> None:
        """Admin view of open bot top-ups (spec section 10, screen B)."""
        if not self._access.is_admin(user_id):
            self._admin.send_text(chat_id, messages.NOT_ADMIN)
            return
        with self._session() as db:
            rows = (
                db.query(Payment)
                .filter(
                    Payment.source == "BOT_TOPUP",
                    Payment.status == PaymentStatus.pending,
                )
                .order_by(Payment.id.desc())
                .limit(10)
                .all()
            )
            buttons = [
                [
                    Button(
                        f"#{p.id} · {_fmt(p.submitted_amount)} تومان", f"tu:card:{p.id}"
                    )
                ]
                for p in rows
            ]
        if not buttons:
            self._admin.send_text(chat_id, messages.NO_PENDING)
            return
        self._admin.send_text(
            chat_id, messages.PENDING_LIST.format(count=len(buttons)), buttons
        )

    def approve(self, admin_id: int, payment_id: int) -> str:
        reviewer = self._access.username_of(admin_id)
        with self._session() as db:
            try:
                payment = service.approve_topup(
                    db,
                    payment_id=payment_id,
                    admin_id=admin_id,
                    created_by=reviewer,
                    reviewed_by=reviewer,
                )
            except service.AlreadyProcessed as error:
                return messages.ALREADY_PROCESSED.format(
                    status=messages.status_label(error.status)
                )
            except service.NotFound:
                return messages.NOT_FOUND
            text, chat_id = self._approved_message(db, payment)
            buttons = self._continue_buttons(db, chat_id)
        _best_effort(self._customer.send_text, chat_id, text, buttons)
        return APPROVED_TOAST

    def reject(
        self, admin_id: int, payment_id: int, reason: Optional[str] = None
    ) -> str:
        reviewer = self._access.username_of(admin_id)
        with self._session() as db:
            try:
                payment = service.reject_topup(
                    db,
                    payment_id=payment_id,
                    admin_id=admin_id,
                    reason=reason,
                    reviewed_by=reviewer,
                )
            except service.AlreadyProcessed as error:
                return messages.ALREADY_PROCESSED.format(
                    status=messages.status_label(error.status)
                )
            except service.NotFound:
                return messages.NOT_FOUND
            chat_id = db.get(User, payment.user_id).telegram_chat_id
            text = service.rejected_text(payment, reason)
        _best_effort(self._customer.send_text, chat_id, text)
        return REJECTED_TOAST

    def ask_reject_reason(
        self, chat_id: int, payment_id: int, card_message_id: Optional[int] = None
    ) -> str:
        """Nothing is rejected here: the admin first picks a reason (or none)."""
        with self._session() as db:
            payment = db.get(Payment, payment_id)
            if payment is None:
                return messages.NOT_FOUND
            if payment.status != PaymentStatus.pending:
                return messages.ALREADY_PROCESSED.format(
                    status=messages.status_label(payment.status.value)
                )
            flow.clear(db, chat_id, "admin")
            flow.set_step(
                db,
                chat_id,
                "admin",
                "REJECT_CHOICE",
                {"payment_id": payment_id, "card_message_id": card_message_id},
            )
        rows = [
            [Button(text, f"tu:rp:{payment_id}:{i}")]
            for i, text in enumerate(messages.REJECT_PRESETS)
        ]
        rows += [
            [
                Button(messages.REJECT_WRITE, f"tu:rw:{payment_id}"),
                Button(messages.REJECT_NONE, f"tu:rn:{payment_id}"),
            ],
            [Button(messages.REJECT_BACK, f"tu:back:{payment_id}")],
        ]
        self._admin.send_text(chat_id, messages.REJECT_ASK.format(id=payment_id), rows)
        return ""

    def _card_id_for(self, db, chat_id: int, payment_id: int) -> Optional[int]:
        state = flow.get_step(db, chat_id, "admin")
        if state is not None and state.payload.get("payment_id") == payment_id:
            return state.payload.get("card_message_id")
        return None

    def reject_with_reason(
        self,
        admin_id: int,
        chat_id: int,
        payment_id: int,
        reason: Optional[str],
        choice_message_id: Optional[int] = None,
        card_message_id: Optional[int] = None,
    ) -> str:
        with self._session() as db:
            card_message_id = card_message_id or self._card_id_for(
                db, chat_id, payment_id
            )
            flow.clear(db, chat_id, "admin")
        toast = self.reject(admin_id, payment_id, reason)
        self._settle_card(chat_id, choice_message_id, payment_id, toast)
        if card_message_id != choice_message_id:
            self._settle_card(chat_id, card_message_id, payment_id, toast)
        return toast

    def start_reject_text(self, chat_id: int, payment_id: int) -> str:
        with self._session() as db:
            card_message_id = self._card_id_for(db, chat_id, payment_id)
            flow.clear(db, chat_id, "admin")
            flow.set_step(
                db,
                chat_id,
                "admin",
                "REJECT_REASON",
                {"payment_id": payment_id, "card_message_id": card_message_id},
            )
        self._admin.send_text(chat_id, messages.REJECT_PROMPT.format(id=payment_id))
        return ""

    def handle_reject_input(
        self, user_id: int, chat_id: int, text: Optional[str]
    ) -> None:
        """One-shot: the typed text is the reason and the request is rejected with it."""
        if not self._access.is_admin(user_id):
            self._admin.send_text(chat_id, messages.NOT_ADMIN)
            return
        reason = (text or "").strip()[: messages.REJECT_MAX]
        with self._session() as db:
            state = flow.get_step(db, chat_id, "admin")
            if state is None or state.step != "REJECT_REASON":
                return
            payment_id, card_message_id = state.payload[
                "payment_id"
            ], state.payload.get("card_message_id")
        if not reason:
            self._admin.send_text(chat_id, messages.REJECT_EMPTY)  # the step stays open
            return
        toast = self.reject_with_reason(
            user_id, chat_id, payment_id, reason, card_message_id=card_message_id
        )
        self._admin.send_text(
            chat_id, toast
        )  # the card is settled; say the outcome here too

    def start_adjust(
        self, chat_id: int, payment_id: int, card_message_id: Optional[int] = None
    ) -> str:
        with self._session() as db:
            flow.clear(db, chat_id, "admin")
            flow.set_step(
                db,
                chat_id,
                "admin",
                "ADJUST_AMOUNT",
                {"payment_id": payment_id, "card_message_id": card_message_id},
            )
        self._admin.send_text(chat_id, messages.ADJUST_PROMPT)
        return ""

    def handle_adjust_input(
        self, chat_id: int, text: Optional[str], user_id: Optional[int] = None
    ) -> None:
        if user_id is not None and not self._access.is_admin(user_id):
            self._admin.send_text(chat_id, messages.NOT_ADMIN)
            return
        amount = parse_toman_amount(text or "")
        with self._session() as db:
            state = flow.get_step(db, chat_id, "admin")
            if state is None or state.step != "ADJUST_AMOUNT":
                return
            if amount is None:
                reply, buttons = messages.BAD_AMOUNT, None
            else:
                payment_id = state.payload["payment_id"]
                try:
                    preview = service.preview_approval(
                        db, payment_id=payment_id, amount=amount
                    )
                except service.AlreadyProcessed as error:
                    flow.clear(db, chat_id, "admin")
                    reply = messages.ALREADY_PROCESSED.format(
                        status=messages.status_label(error.status)
                    )
                    buttons = None
                except service.NotFound:
                    flow.clear(db, chat_id, "admin")
                    reply, buttons = messages.NOT_FOUND, None
                else:
                    flow.set_step(db, chat_id, "admin", "PREVIEW", {"amount": amount})
                    reply = messages.PREVIEW.format(
                        amount=_fmt(preview["amount"]),
                        bonus=_fmt(preview["bonus"]),
                        credited=_fmt(preview["credited"]),
                    )
                    buttons = [
                        [
                            Button("✅ تأیید نهایی", f"tu:ok:{payment_id}"),
                            Button("↩️ بازگشت", f"tu:back:{payment_id}"),
                        ]
                    ]
        self._admin.send_text(chat_id, reply, buttons)

    def confirm_adjust(
        self,
        admin_id: int,
        chat_id: int,
        payment_id: int,
        preview_message_id: Optional[int] = None,
    ) -> str:
        reviewer = self._access.username_of(admin_id)
        with self._session() as db:
            state = flow.get_step(db, chat_id, "admin")
            if (
                state is None
                or state.step != "PREVIEW"
                or state.payload.get("payment_id") != payment_id
            ):
                return messages.EXPIRED
            amount = state.payload["amount"]  # server-side, never from callback data
            card_message_id = state.payload.get("card_message_id")
            try:
                payment = service.adjust_and_approve(
                    db,
                    payment_id=payment_id,
                    admin_id=admin_id,
                    new_amount=amount,
                    reviewed_by=reviewer,
                )
            except service.AlreadyProcessed as error:
                flow.clear(db, chat_id, "admin")
                return messages.ALREADY_PROCESSED.format(
                    status=messages.status_label(error.status)
                )
            except service.NotFound:
                flow.clear(db, chat_id, "admin")
                return messages.NOT_FOUND
            flow.clear(db, chat_id, "admin")
            text, customer_chat = self._approved_message(db, payment)
            buttons = self._continue_buttons(db, customer_chat)
        _best_effort(self._customer.send_text, customer_chat, text, buttons)
        self._settle_card(chat_id, card_message_id, payment_id, messages.CARD_ADJUSTED)
        if preview_message_id is not None:
            _best_effort(
                self._admin.edit_text,
                chat_id,
                preview_message_id,
                messages.CARD_ADJUSTED,
            )
        return APPROVED_TOAST

    def back_to_card(self, chat_id: int, payment_id: int) -> str:
        with self._session() as db:
            flow.clear(db, chat_id, "admin")
            payment = db.get(Payment, payment_id)
            if payment is None:
                return messages.NOT_FOUND
            text = self._card_text(db, payment)
        self._admin.send_text(chat_id, text, self._card_buttons(payment_id))
        return ""

    # ---- cards ---------------------------------------------------------------

    def post_card(self, payment_id: int) -> None:
        """Send a new request's card to every admin who gets receipts.

        Raises when nobody got it, so the caller can report it another way."""
        with self._session() as db:
            payment = db.get(Payment, payment_id)
            text = self._card_text(db, payment)
            receipt_ref = payment.receipt_file_id
        receipt = self._fetch_receipt(receipt_ref)
        caption = messages.RECEIPT_CAPTION.format(id=payment_id)
        posted = False
        for admin_id in self._access.receipt_recipients():
            if receipt is not None and is_pdf(
                receipt
            ):  # by its bytes, not its declared type
                _best_effort(
                    self._admin.send_document,
                    admin_id,
                    receipt,
                    f"receipt-{payment_id}.pdf",
                    caption,
                )
            elif receipt is not None:
                _best_effort(self._admin.send_photo, admin_id, receipt, caption)
            try:
                self._admin.send_text(admin_id, text, self._card_buttons(payment_id))
                posted = True
            except Exception:  # one admin who blocked the bot must not stop the others
                logger.exception(
                    "could not post top-up card %s to an admin", payment_id
                )
        if not posted:
            raise RuntimeError(f"no admin got the card of top-up {payment_id}")

    def _fetch_receipt(self, receipt_ref: Optional[str]) -> Optional[bytes]:
        """Receipt bytes from the customer bot. Telegram file_ids are per-bot, so the
        admin bot cannot send the customer bot's file_id: it must re-upload the bytes.
        """
        if not receipt_ref:
            return None
        try:
            return self._customer.download_receipt(receipt_ref)
        except Exception:
            logger.exception("could not download top-up receipt %s", receipt_ref)
            return None

    def _settle_card(
        self,
        chat_id: Optional[int],
        message_id: Optional[int],
        payment_id: int,
        outcome: str,
    ) -> None:
        """Replace a decided card with its outcome and no buttons, so it cannot be tapped again."""
        if message_id is None:
            return
        line = {
            APPROVED_TOAST: messages.CARD_APPROVED,
            REJECTED_TOAST: messages.CARD_REJECTED,
        }.get(outcome, outcome)
        with self._session() as db:
            payment = db.get(Payment, payment_id)
            text = f"{self._card_text(db, payment)}\n\n{line}"
        _best_effort(self._admin.edit_text, chat_id, message_id, text)

    def _card_text(self, db, payment: Payment) -> str:
        user = db.get(User, payment.user_id)
        account = db.get(PaymentAccount, payment.payment_account_id)
        bonus = calculate_bonus(
            payment.submitted_amount,
            BonusRule(account.bonus_threshold, account.bonus_percent),
        )
        text = messages.ADMIN_CARD.format(
            id=payment.id,
            user=user.username,
            destination=account.bank_name or account.card_number,
            amount=_fmt(payment.submitted_amount),
            bonus=_fmt(bonus),
        )
        if payment.receipt_fingerprint:
            other = (
                db.query(Payment.id)
                .filter(
                    Payment.receipt_fingerprint == payment.receipt_fingerprint,
                    Payment.id != payment.id,
                )
                .first()
            )
            if other:
                text += "\n" + messages.DUPLICATE_RECEIPT.format(other_id=other[0])
        return text

    @staticmethod
    def _card_buttons(payment_id: int) -> List[List[Button]]:
        return [
            [
                Button("✅ تأیید", f"tu:a:{payment_id}"),
                Button("✏️ اصلاح مبلغ", f"tu:adj:{payment_id}"),
                Button("❌ رد", f"tu:r:{payment_id}"),
            ]
        ]

    @staticmethod
    def _continue_buttons(db, chat_id):
        """The "continue purchase" button; its failure must never cost the customer the message."""
        try:
            return resume.buttons(db, chat_id)
        except Exception:
            logger.exception("could not build the continue-purchase button")
            return None

    def _approved_message(self, db, payment: Payment):
        return (
            service.approved_text(payment),
            db.get(User, payment.user_id).telegram_chat_id,
        )
