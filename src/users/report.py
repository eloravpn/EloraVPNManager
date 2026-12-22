"""The HTML report the bot sends when the admin forwards a customer's message."""

from datetime import datetime
from html import escape
from typing import Optional

import humanize
from sqlalchemy import func
from sqlalchemy.orm import Session

from src.accounts.models import Account
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.users import service

MAX_ACCOUNTS = 10


def forward_report(db: Session, sender, sender_name: Optional[str]) -> str:
    """`sender` is Telegram's forward_from; it is None when the sender hides it."""
    if sender is None:
        if sender_name:
            # never match by name: two customers can share one
            return (
                f"🔒 <b>{escape(sender_name)}</b> hides their identity on forwards, "
                "so I can't tell which customer this is."
            )
        return "This message was not from a person, so there is no customer to look up."

    user = service.get_user_by_telegram_chat_id(db, sender.id)
    if not user:
        return (
            f"Not a customer yet: <b>{escape(sender.full_name)}</b> "
            f"(chat id <code>{sender.id}</code>)"
        )
    service.attach_user_stats(db, [user])

    name = " ".join(filter(None, [user.first_name, user.last_name])) or user.username
    handle = f"  @{escape(user.telegram_username)}" if user.telegram_username else ""
    flags = "".join(
        [
            " · 🚫 banned" if user.banned else "",
            " · disabled" if not user.enable else "",
        ]
    )
    lines = [
        f"👤 <b>{escape(name)}</b>{handle}  (chat id <code>{sender.id}</code>)",
        f"Joined {_date(user.created_at)} · Balance: {user.balance or 0:,}{flags}",
        f"Invited by: {escape(user.referrer_name or '-')}",
        f"Friends invited: {user.invited_count}",
        f"Orders: {user.orders_count} · spent {user.total_spent:,} · "
        f"paid {user.total_paid:,} · bonus {user.bonus_total:,}",
        _last_purchase(db, user.id),
        f"Active accounts: {user.active_accounts} of {user.total_accounts}",
    ]

    accounts = (
        db.query(Account)
        .filter(
            Account.user_id == user.id,
            service.active_account_condition(datetime.utcnow()),
        )
        .order_by(Account.expired_at, Account.id)
        .all()
    )
    lines += [_account(a) for a in accounts[:MAX_ACCOUNTS]]
    if len(accounts) > MAX_ACCOUNTS:
        lines.append(f"  … and {len(accounts) - MAX_ACCOUNTS} more")
    return "\n".join(lines)


def _last_purchase(db: Session, user_id: int) -> str:
    order = (
        db.query(Order)
        .filter(
            Order.user_id == user_id,
            Order.status.in_([OrderStatus.paid, OrderStatus.completed]),
            # free test accounts are not purchases
            Order.total
            - func.coalesce(Order.total_discount_amount, 0)
            - Order.refunded_amount
            > 0,
        )
        .order_by(Order.created_at.desc(), Order.id.desc())
        .first()
    )
    if not order:
        return "Last purchase: none"
    total = (order.total or 0) - (order.total_discount_amount or 0)
    return (
        f"Last purchase: {_date(order.created_at)}, {_size(order.data_limit)} / "
        f"{order.duration} days, {total:,}"
    )


def _account(account: Account) -> str:
    limit = account.data_limit or 0
    usage = (
        f"{100 * (account.used_traffic or 0) / limit:.0f}% of {_size(limit)}"
        if limit > 0
        else "unlimited"
    )
    expiry = (
        f"expires {_date(account.expired_at)}"
        if account.expired_at
        else "never expires"
    )
    return f"  ✅ <code>{escape(account.email)}</code>  {usage}, {expiry}"


def _size(size: Optional[int]) -> str:
    return (
        humanize.naturalsize(size, binary=True, format="%.1f") if size else "unlimited"
    )


def _date(value: Optional[datetime]) -> str:
    return value.strftime("%Y-%m-%d") if value else "-"
