from __future__ import annotations

import logging
from typing import Callable, Iterable, List, Optional

from src.commerce.models import Payment, PaymentAccount
from src.commerce.schemas import PaymentStatus
from src.topup import flow, messages, service
from src.topup.bonus import BonusRule, calculate_bonus, parse_toman_amount
from src.topup.messenger import Button, Messenger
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
        admin_ids: Iterable[int],
        customer: Messenger,
        admin: Messenger,
    ):
        self._session = session_factory  # callable -> context manager yielding a Session
        self._admins = set(admin_ids)
        self._customer = customer
        self._admin = admin

    # ---- callbacks: button tokens tu:<action>:<payment_id> -------------------

    def handle_callback(self, *, user_id: int, chat_id: int, data: str,
                        message_id: Optional[int] = None) -> str:
        if user_id not in self._admins:
            return messages.NOT_ADMIN
        _, action, raw_id = data.split(":")
        payment_id = int(raw_id)
        if action == "a":
            toast = self.approve(user_id, payment_id)
            self._settle_card(chat_id, message_id, payment_id, toast)
            return toast
        if action == "r":
            toast = self.reject(user_id, payment_id)
            self._settle_card(chat_id, message_id, payment_id, toast)
            return toast
        if action == "adj":
            return self.start_adjust(chat_id, payment_id, card_message_id=message_id)
        if action == "ok":
            return self.confirm_adjust(user_id, chat_id, payment_id, preview_message_id=message_id)
        if action in ("back", "card"):
            return self.back_to_card(chat_id, payment_id)
        return ""

    def list_pending(self, user_id: int, chat_id: int) -> None:
        """Admin view of open bot top-ups (spec section 10, screen B)."""
        if user_id not in self._admins:
            self._admin.send_text(chat_id, messages.NOT_ADMIN)
            return
        with self._session() as db:
            rows = (
                db.query(Payment)
                .filter(Payment.source == "BOT_TOPUP", Payment.status == PaymentStatus.pending)
                .order_by(Payment.id.desc())
                .limit(10)
                .all()
            )
            buttons = [
                [Button(f"#{p.id} · {_fmt(p.submitted_amount)} تومان", f"tu:card:{p.id}")]
                for p in rows
            ]
        if not buttons:
            self._admin.send_text(chat_id, messages.NO_PENDING)
            return
        self._admin.send_text(chat_id, messages.PENDING_LIST.format(count=len(buttons)), buttons)

    def approve(self, admin_id: int, payment_id: int) -> str:
        with self._session() as db:
            try:
                payment = service.approve_topup(db, payment_id=payment_id, admin_id=admin_id)
            except service.AlreadyProcessed as error:
                return messages.ALREADY_PROCESSED.format(status=messages.status_label(error.status))
            except service.NotFound:
                return messages.NOT_FOUND
            text, chat_id = self._approved_message(db, payment)
        _best_effort(self._customer.send_text, chat_id, text)
        return APPROVED_TOAST

    def reject(self, admin_id: int, payment_id: int, reason: Optional[str] = None) -> str:
        with self._session() as db:
            try:
                payment = service.reject_topup(db, payment_id=payment_id, admin_id=admin_id, reason=reason)
            except service.AlreadyProcessed as error:
                return messages.ALREADY_PROCESSED.format(status=messages.status_label(error.status))
            except service.NotFound:
                return messages.NOT_FOUND
            chat_id = db.get(User, payment.user_id).telegram_chat_id
            text = messages.REJECTED.format(
                id=payment.id,
                reason=messages.REJECT_REASON.format(reason=reason) if reason else "",
            )
        _best_effort(self._customer.send_text, chat_id, text)
        return REJECTED_TOAST

    def start_adjust(self, chat_id: int, payment_id: int, card_message_id: Optional[int] = None) -> str:
        with self._session() as db:
            flow.clear(db, chat_id, "admin")
            flow.set_step(db, chat_id, "admin", "ADJUST_AMOUNT",
                          {"payment_id": payment_id, "card_message_id": card_message_id})
        self._admin.send_text(chat_id, messages.ADJUST_PROMPT)
        return ""

    def handle_adjust_input(self, chat_id: int, text: Optional[str]) -> None:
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
                    preview = service.preview_approval(db, payment_id=payment_id, amount=amount)
                except service.AlreadyProcessed as error:
                    flow.clear(db, chat_id, "admin")
                    reply = messages.ALREADY_PROCESSED.format(status=messages.status_label(error.status))
                    buttons = None
                else:
                    flow.set_step(db, chat_id, "admin", "PREVIEW", {"amount": amount})
                    reply = messages.PREVIEW.format(
                        amount=_fmt(preview["amount"]), bonus=_fmt(preview["bonus"]),
                        credited=_fmt(preview["credited"]),
                    )
                    buttons = [[Button("✅ تأیید نهایی", f"tu:ok:{payment_id}"),
                                Button("↩️ بازگشت", f"tu:back:{payment_id}")]]
        self._admin.send_text(chat_id, reply, buttons)

    def confirm_adjust(self, admin_id: int, chat_id: int, payment_id: int,
                       preview_message_id: Optional[int] = None) -> str:
        with self._session() as db:
            state = flow.get_step(db, chat_id, "admin")
            if state is None or state.step != "PREVIEW" or state.payload.get("payment_id") != payment_id:
                return messages.EXPIRED
            amount = state.payload["amount"]  # server-side, never from callback data
            card_message_id = state.payload.get("card_message_id")
            try:
                payment = service.adjust_and_approve(
                    db, payment_id=payment_id, admin_id=admin_id, new_amount=amount
                )
            except service.AlreadyProcessed as error:
                flow.clear(db, chat_id, "admin")
                return messages.ALREADY_PROCESSED.format(status=messages.status_label(error.status))
            flow.clear(db, chat_id, "admin")
            text, customer_chat = self._approved_message(db, payment)
        _best_effort(self._customer.send_text, customer_chat, text)
        self._settle_card(chat_id, card_message_id, payment_id, messages.CARD_ADJUSTED)
        if preview_message_id is not None:
            _best_effort(self._admin.edit_text, chat_id, preview_message_id, messages.CARD_ADJUSTED)
        return APPROVED_TOAST

    def back_to_card(self, chat_id: int, payment_id: int) -> str:
        with self._session() as db:
            flow.clear(db, chat_id, "admin")
            payment = db.get(Payment, payment_id)
            text = self._card_text(db, payment)
        self._admin.send_text(chat_id, text, self._card_buttons(payment_id))
        return ""

    # ---- cards ---------------------------------------------------------------

    def post_card(self, payment_id: int) -> None:
        """Send a new request's card to every admin."""
        with self._session() as db:
            payment = db.get(Payment, payment_id)
            text = self._card_text(db, payment)
            receipt_ref = payment.receipt_file_id
        receipt = self._fetch_receipt(receipt_ref)
        caption = messages.RECEIPT_CAPTION.format(id=payment_id)
        for admin_id in self._admins:
            if receipt is not None:
                _best_effort(self._admin.send_photo, admin_id, receipt, caption)
            self._admin.send_text(admin_id, text, self._card_buttons(payment_id))

    def _fetch_receipt(self, receipt_ref: Optional[str]) -> Optional[bytes]:
        """Receipt bytes from the customer bot. Telegram file_ids are per-bot, so the
        admin bot cannot send the customer bot's file_id: it must re-upload the bytes."""
        if not receipt_ref:
            return None
        try:
            return self._customer.download_receipt(receipt_ref)
        except Exception:
            logger.exception("could not download top-up receipt %s", receipt_ref)
            return None

    def _settle_card(self, chat_id: Optional[int], message_id: Optional[int],
                     payment_id: int, outcome: str) -> None:
        """Replace a decided card with its outcome and no buttons, so it cannot be tapped again."""
        if message_id is None:
            return
        line = {APPROVED_TOAST: messages.CARD_APPROVED, REJECTED_TOAST: messages.CARD_REJECTED}.get(outcome, outcome)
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
                .filter(Payment.receipt_fingerprint == payment.receipt_fingerprint,
                        Payment.id != payment.id)
                .first()
            )
            if other:
                text += "\n" + messages.DUPLICATE_RECEIPT.format(other_id=other[0])
        return text

    @staticmethod
    def _card_buttons(payment_id: int) -> List[List[Button]]:
        return [[
            Button("✅ تأیید", f"tu:a:{payment_id}"),
            Button("✏️ اصلاح مبلغ", f"tu:adj:{payment_id}"),
            Button("❌ رد", f"tu:r:{payment_id}"),
        ]]

    def _approved_message(self, db, payment: Payment):
        user = db.get(User, payment.user_id)
        credited = payment.total + payment.bonus_amount
        if payment.total != payment.submitted_amount:
            text = messages.ADJUSTED.format(
                id=payment.id, amount=_fmt(payment.total),
                submitted=_fmt(payment.submitted_amount),
                bonus=_fmt(payment.bonus_amount), credited=_fmt(credited),
            )
        else:
            text = messages.APPROVED.format(
                id=payment.id, amount=_fmt(payment.total),
                bonus=_fmt(payment.bonus_amount), credited=_fmt(credited),
            )
        return text, user.telegram_chat_id
