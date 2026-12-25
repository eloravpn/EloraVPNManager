from __future__ import annotations

from typing import List, Optional

from src.activity.changes import snapshot
from src.commerce.models import Payment, PaymentAccount
from src.commerce.schemas import PaymentStatus
from src.topup import flow, messages, service
from src.topup.access import AdminAccess
from src.topup.bonus import parse_whole_number
from src.topup.config import record_edit, set_bonus_rule
from src.topup.messenger import Button, Messenger

EDIT_STEPS = {"EDIT_THRESHOLD", "EDIT_PERCENT"}


def _fmt(amount: Optional[int]) -> str:
    return messages.NO_THRESHOLD if amount is None else f"{amount:,}"


class AccountAdmin:
    """Admin menu, account list, and bonus settings. Tokens use the ta: prefix."""

    def __init__(self, session_factory, access: AdminAccess, admin: Messenger):
        self._session = (
            session_factory  # callable -> context manager yielding a Session
        )
        self._access = access
        self._admin = admin

    def _allowed(self, user_id: int, chat_id: int) -> bool:
        if self._access.is_admin(user_id):
            return True
        self._admin.send_text(chat_id, messages.NOT_ADMIN)
        return False

    def _may_edit(self, user_id: int, chat_id: int) -> bool:
        if self._access.is_owner(user_id):
            return True
        self._admin.send_text(chat_id, messages.NOT_OWNER)
        return False

    # ---- screens ----------------------------------------------------------------

    def menu(self, user_id: int, chat_id: int) -> None:
        """Screen A."""
        if not self._allowed(user_id, chat_id):
            return
        with self._session() as db:
            pending = (
                db.query(Payment)
                .filter(
                    Payment.source == "BOT_TOPUP",
                    Payment.status == PaymentStatus.pending,
                )
                .count()
            )
        buttons = [
            [Button(messages.MENU_PENDING.format(count=pending), "ta:pend")],
            [Button(messages.MENU_ACCOUNTS, "ta:accts")],
            [Button(messages.MENU_HELP, "ta:help")],
        ]
        self._admin.send_text(chat_id, messages.MENU_TITLE, buttons)

    def start(self, user_id: int, chat_id: int) -> None:
        """/start: welcome, then the admin menu (non-admins get the refusal)."""
        if not self._allowed(user_id, chat_id):
            return
        self._admin.send_text(chat_id, messages.START_WELCOME)
        self.menu(user_id, chat_id)

    def help(self, user_id: int, chat_id: int) -> None:
        """/help: list the commands this user may run."""
        commands = (
            messages.ADMIN_COMMANDS
            if self._access.is_admin(user_id)
            else messages.PUBLIC_COMMANDS
        )
        lines = [f"/{name} — {description}" for name, description in commands]
        self._admin.send_text(chat_id, "\n".join([messages.HELP_TITLE, *lines]))

    def list_accounts(self, user_id: int, chat_id: int) -> None:
        """Screen E."""
        if not self._allowed(user_id, chat_id):
            return
        with self._session() as db:
            accounts = db.query(PaymentAccount).order_by(PaymentAccount.id).all()
            lines, buttons = [], []
            for account in accounts:
                if account.bonus_threshold is not None and account.bonus_percent:
                    lines.append(
                        messages.ACCOUNT_BONUS_ON.format(
                            bank=account.bank_name,
                            percent=account.bonus_percent,
                            threshold=_fmt(account.bonus_threshold),
                        )
                    )
                else:
                    lines.append(
                        messages.ACCOUNT_BONUS_OFF.format(bank=account.bank_name)
                    )
                buttons.append([Button(lines[-1], f"ta:acc:{account.id}")])
        self._admin.send_text(
            chat_id, "\n".join([messages.ACCOUNTS_TITLE, *lines]), buttons
        )

    def show_account(self, user_id: int, chat_id: int, account_id: int) -> None:
        """Screen F."""
        if not self._allowed(user_id, chat_id):
            return
        with self._session() as db:
            account = db.get(PaymentAccount, account_id)
            if account is None:
                self._admin.send_text(chat_id, messages.ACCOUNT_NOT_FOUND)
                return
            text = messages.ACCOUNT_DETAIL.format(
                bank=account.bank_name,
                tail=(
                    (account.account_number or account.card_number or "")[-4:] or "----"
                ),
                status=messages.STATUS_ON if account.enable else messages.STATUS_OFF,
                threshold=_fmt(account.bonus_threshold),
                percent=f"{account.bonus_percent or 0}٪",
            )
        buttons = []
        if self._access.is_owner(user_id):
            buttons = [
                [Button("تغییر وضعیت", f"ta:st:{account_id}")],
                [
                    Button("ویرایش آستانه", f"ta:thr:{account_id}"),
                    Button("ویرایش درصد", f"ta:pct:{account_id}"),
                ],
                [Button("حذف بونس", f"ta:del:{account_id}")],
            ]
        buttons.append([Button("بازگشت", "ta:accts")])
        self._admin.send_text(chat_id, text, buttons)

    # ---- actions ----------------------------------------------------------------

    def start_edit(
        self, user_id: int, chat_id: int, account_id: int, field: str
    ) -> None:
        """Screen G: field is 'thr' or 'pct'."""
        if not self._may_edit(user_id, chat_id):
            return
        step = "EDIT_THRESHOLD" if field == "thr" else "EDIT_PERCENT"
        with self._session() as db:
            if db.get(PaymentAccount, account_id) is None:
                self._admin.send_text(chat_id, messages.ACCOUNT_NOT_FOUND)
                return
            flow.clear(db, chat_id, "admin")
            flow.set_step(
                db,
                chat_id,
                "admin",
                step,
                {"account_id": account_id, "admin_id": user_id},
            )
        prompt = (
            messages.EDIT_THRESHOLD_PROMPT
            if field == "thr"
            else messages.EDIT_PERCENT_PROMPT
        )
        self._admin.send_text(chat_id, prompt)

    def handle_edit_input(
        self, user_id: int, chat_id: int, text: Optional[str]
    ) -> None:
        reply = None
        with self._session() as db:
            state = flow.get_step(db, chat_id, "admin")
            if state is None or state.step not in EDIT_STEPS:
                return
            admin_id = state.payload["admin_id"]
            if user_id != admin_id:  # someone else in a group
                return
            # they may have lost the right since the question was asked
            if not self._may_edit(admin_id, chat_id):
                flow.clear(db, chat_id, "admin")
                return
            account_id = state.payload["account_id"]
            account = db.get(PaymentAccount, account_id)
            if account is None:
                flow.clear(db, chat_id, "admin")
                reply = messages.ACCOUNT_NOT_FOUND
            else:
                raw = (text or "").strip()
                threshold, percent = account.bonus_threshold, account.bonus_percent
                if state.step == "EDIT_THRESHOLD":
                    value = None if raw == "-" else parse_whole_number(raw)
                    valid = raw == "-" or value is not None
                    threshold = value
                else:
                    value = parse_whole_number(raw)
                    valid = value is not None and value <= 100
                    percent = value
                if not valid:
                    reply = messages.EDIT_BAD
                else:
                    try:
                        set_bonus_rule(
                            db,
                            account_id=account_id,
                            threshold=threshold,
                            percent=percent,
                            admin_id=admin_id,
                            admin_username=self._access.username_of(admin_id),
                        )
                    except service.InvalidBonusRule:
                        reply = messages.EDIT_BAD
                    else:
                        flow.clear(db, chat_id, "admin")
                        reply = messages.EDIT_SAVED
        self._admin.send_text(
            chat_id, reply
        )  # invalid input keeps the step: retry or /cancel

    def remove_bonus(self, user_id: int, chat_id: int, account_id: int) -> None:
        if not self._may_edit(user_id, chat_id):
            return
        with self._session() as db:
            try:
                set_bonus_rule(
                    db,
                    account_id=account_id,
                    threshold=None,
                    percent=None,
                    admin_id=user_id,
                    admin_username=self._access.username_of(user_id),
                )
            except service.NotFound:
                self._admin.send_text(chat_id, messages.ACCOUNT_NOT_FOUND)
                return
        self.show_account(user_id, chat_id, account_id)

    def toggle_status(self, user_id: int, chat_id: int, account_id: int) -> None:
        if not self._may_edit(user_id, chat_id):
            return
        with self._session() as db:
            account = db.get(PaymentAccount, account_id)
            if account is None:
                self._admin.send_text(chat_id, messages.ACCOUNT_NOT_FOUND)
                return
            before = snapshot("payment_account", account)
            old, new = bool(account.enable), not account.enable
            account.enable = new
            self._access.record(
                db,
                user_id,
                "payment_account_edited",
                {"payment_account_id": account_id, "enable": {"old": old, "new": new}},
            )
            record_edit(db, before, account)
            db.commit()
        self.show_account(user_id, chat_id, account_id)

    def cancel(self, chat_id: int) -> None:
        with self._session() as db:
            flow.clear(db, chat_id, "admin")
        self._admin.send_text(chat_id, messages.EDIT_CANCELLED)

    # ---- callbacks: ta:<action>[:<account_id>] ----------------------------------

    def handle_callback(self, *, user_id: int, chat_id: int, data: str) -> str:
        parts = data.split(":")
        action = parts[1]
        if action == "accts":
            self.list_accounts(user_id, chat_id)
        elif action == "menu":
            self.menu(user_id, chat_id)
        elif action == "help":
            self.help(user_id, chat_id)
        elif action == "acc":
            self.show_account(user_id, chat_id, int(parts[2]))
        elif action == "thr":
            self.start_edit(user_id, chat_id, int(parts[2]), "thr")
        elif action == "pct":
            self.start_edit(user_id, chat_id, int(parts[2]), "pct")
        elif action == "del":
            self.remove_bonus(user_id, chat_id, int(parts[2]))
        elif action == "st":
            self.toggle_status(user_id, chat_id, int(parts[2]))
        return ""
