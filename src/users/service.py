from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Tuple, Optional

from sqlalchemy import and_, case, cast, exists, func, or_, select, String
from sqlalchemy.orm import Session, selectinload

from src import messages, config
from src.accounts.models import Account
from src.activity.changes import diff, snapshot, take
from src.activity.service import record
from src.commerce.models import Order, Payment, Transaction
from src.commerce.exc import HasHistoryError
from src.commerce.reports import booked_as
from src.commerce.schemas import OrderStatus, PaymentStatus
from src.commerce.schemas import TransactionCreate, TransactionType
from src.commerce.service import create_transaction
from src.discount.rules import spent_amount
from src.referral.models import Referral
from src.users.models import User, USERNAME_REGEXP
from src.users.schemas import UserCreate, UserModify

# Table alias (not orm.aliased) so importing this module never forces mapper setup.
_Referred = User.__table__.alias("referred")

# Correlated sub-selects used for sorting the users list by derived metrics.
_invited_count_sq = (
    select(func.count(_Referred.c.id))
    .where(_Referred.c.referral_user_id == User.id)
    .correlate(User)
    .scalar_subquery()
)
_spent_sq = (
    select(func.coalesce(func.sum(spent_amount()), 0))
    .where(Order.user_id == User.id)
    .correlate(User)
    .scalar_subquery()
)

UserSortingOptions = Enum(
    "UserSortingOptions",
    {
        "created": User.created_at.asc(),
        "-created": User.created_at.desc(),
        "modified": User.modified_at.asc(),
        "-modified": User.modified_at.desc(),
        "first_name": User.first_name.asc(),
        "-first_name": User.first_name.desc(),
        "last_name": User.last_name.asc(),
        "-last_name": User.last_name.desc(),
        "telegram_username": User.telegram_username.asc(),
        "-telegram_username": User.telegram_username.desc(),
        "balance": User.balance.asc(),
        "-balance": User.balance.desc(),
        "invited": _invited_count_sq.asc(),
        "-invited": _invited_count_sq.desc(),
        "spent": _spent_sq.asc(),
        "-spent": _spent_sq.desc(),
    },
)


class UserSegment(str, Enum):
    """Quick-filter segments shown as tabs on the panel Users page."""

    all = "all"
    active = "active"
    debt = "debt"
    balance = "balance"
    referrers = "referrers"
    no_accounts = "no_accounts"
    new = "new"
    disabled = "disabled"


NEW_USER_DAYS = 7


def active_account_condition(now: datetime):
    """Same rule as the panel's isAccountActive: enabled, not expired, under quota."""
    return and_(
        Account.enable.is_(True),
        or_(Account.expired_at.is_(None), Account.expired_at > now),
        or_(
            Account.data_limit.is_(None),
            Account.data_limit <= 0,
            func.coalesce(Account.used_traffic, 0) < Account.data_limit,
        ),
    )


def _segment_condition(segment: UserSegment, now: datetime):
    if segment == UserSegment.active:
        return exists().where(Account.user_id == User.id, active_account_condition(now))
    if segment == UserSegment.debt:
        return User.balance < 0
    if segment == UserSegment.balance:
        return User.balance > 0
    if segment == UserSegment.referrers:
        return exists().where(_Referred.c.referral_user_id == User.id)
    if segment == UserSegment.no_accounts:
        return ~exists().where(Account.user_id == User.id)
    if segment == UserSegment.new:
        return User.created_at >= now - timedelta(days=NEW_USER_DAYS)
    if segment == UserSegment.disabled:
        return or_(User.enable.is_(False), User.banned.is_(True))
    return None


def count_user_segments(db: Session) -> Dict[str, int]:
    now = datetime.utcnow()
    counts = {}
    for segment in UserSegment:
        query = db.query(func.count(User.id))
        cond = _segment_condition(segment, now)
        if cond is not None:
            query = query.filter(cond)
        counts[segment.value] = query.scalar() or 0
    return counts


def attach_user_stats(db: Session, users: List[User]) -> List[User]:
    """Attach per-user aggregates in a fixed number of grouped queries (no N+1)."""
    ids = [u.id for u in users]
    if not ids:
        return users
    now = datetime.utcnow()

    accounts = {
        row[0]: (row[1], row[2])
        for row in db.query(
            Account.user_id,
            func.count(Account.id),
            func.sum(case((active_account_condition(now), 1), else_=0)),
        )
        .filter(Account.user_id.in_(ids))
        .group_by(Account.user_id)
    }
    invited = dict(
        db.query(User.referral_user_id, func.count(User.id))
        .filter(User.referral_user_id.in_(ids))
        .group_by(User.referral_user_id)
        .all()
    )
    bonus = dict(
        db.query(Transaction.user_id, func.sum(Transaction.amount))
        .filter(Transaction.user_id.in_(ids), booked_as() == TransactionType.bonus)
        .group_by(Transaction.user_id)
        .all()
    )
    paid = dict(
        db.query(Payment.user_id, func.sum(Payment.total))
        .filter(Payment.user_id.in_(ids), Payment.status == PaymentStatus.paid)
        .group_by(Payment.user_id)
        .all()
    )
    orders = {
        row[0]: (row[1], row[2], row[3])
        for row in db.query(
            Order.user_id,
            func.count(Order.id),
            func.sum(spent_amount()),
            func.max(Order.created_at),
        )
        .filter(Order.user_id.in_(ids), Order.status != OrderStatus.canceled)
        .group_by(Order.user_id)
    }
    referrer_ids = {u.referral_user_id for u in users if u.referral_user_id}
    referrers = (
        {r.id: r for r in db.query(User).filter(User.id.in_(referrer_ids))}
        if referrer_ids
        else {}
    )

    for user in users:
        total_accounts, active_accounts = accounts.get(user.id, (0, 0))
        orders_count, spent, last_order_at = orders.get(user.id, (0, 0, None))
        user.total_accounts = int(total_accounts or 0)
        user.active_accounts = int(active_accounts or 0)
        user.invited_count = int(invited.get(user.id) or 0)
        user.bonus_total = int(bonus.get(user.id) or 0)
        user.total_paid = int(paid.get(user.id) or 0)
        user.total_spent = int(spent or 0)
        user.orders_count = int(orders_count or 0)
        user.last_order_at = last_order_at
        referrer = referrers.get(user.referral_user_id)
        # Plain name: User.full_name is markdown-escaped for Telegram.
        user.referrer_name = (
            " ".join(filter(None, [referrer.first_name, referrer.last_name])) or None
            if referrer
            else None
        )
    return users


def create_user(db: Session, user: UserCreate):
    db_user = User(
        referral_user_id=user.referral_user_id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        hashed_password=user.hashed_password,
        description=user.description,
        telegram_chat_id=user.telegram_chat_id,
        phone_number=user.phone_number,
        telegram_username=user.telegram_username,
        enable=user.enable,
        banned=user.banned,
        force_join_channel=user.force_join_channel,
    )

    db.add(db_user)
    db.flush()
    record(
        db,
        "customer.registered",
        user_id=db_user.id,
        summary="Customer registered",
        details={"inviter_id": user.referral_user_id},
    )
    db.commit()
    db.refresh(db_user)

    return db_user


def update_user(db: Session, db_user: User, modify: UserModify):
    before = snapshot("customer", db_user)
    db_user.username = modify.username
    db_user.first_name = modify.first_name
    db_user.last_name = modify.last_name
    db_user.description = modify.description
    db_user.telegram_chat_id = modify.telegram_chat_id
    db_user.telegram_username = modify.telegram_username
    db_user.phone_number = modify.phone_number
    db_user.enable = modify.enable
    db_user.banned = modify.banned
    db_user.force_join_channel = modify.force_join_channel

    changes = diff("customer", before, db_user)
    if take(changes, "banned"):
        record(
            db,
            "customer.banned" if db_user.banned else "customer.unbanned",
            user_id=db_user.id,
            summary="Customer banned" if db_user.banned else "Customer unbanned",
        )
    if changes:
        record(
            db,
            "customer.edited",
            user_id=db_user.id,
            summary="Customer edited",
            details=changes,
        )
    db.commit()
    db.refresh(db_user)

    return db_user


def update_user_balance(db: Session, db_user: User, new_balance: int = 0):
    db_user.balance = new_balance

    db.commit()
    db.refresh(db_user)

    return db_user


def update_user_info(
    db: Session,
    db_user: User,
    username=str,
    first_name=str,
    last_name=str,
    telegram_username=str,
):
    db_user.username = username
    db_user.first_name = first_name
    db_user.last_name = last_name
    db_user.telegram_username = telegram_username

    db.commit()
    db.refresh(db_user)

    return db_user


def release_telegram_username(db: Session, telegram_username, keep_user_id=None):
    """Bot path only (never the panel): Telegram has one live holder per name.

    Clears the name on any other row and flushes (no commit), so the caller's
    own commit saves "cleared here, set there" together or not at all. Exact
    match, like the unique constraint.
    """
    if not telegram_username:
        return
    query = db.query(User).filter(User.telegram_username == telegram_username)
    if keep_user_id is not None:
        query = query.filter(User.id != keep_user_id)
    for old in query.all():
        old.telegram_username = None
    db.flush()  # must hit the DB before the new holder's write


def pick_free_username(db: Session, preferred, telegram_id) -> str:
    """Internal username for a new bot customer: Telegram name, else ID based."""
    candidates = [preferred, str(telegram_id), f"tg_{telegram_id}"]
    candidates += [f"tg_{telegram_id}_{n}" for n in range(2, 10)]
    for name in candidates:
        if not name or not USERNAME_REGEXP.match(str(name)):
            continue
        if not db.query(User.id).filter(User.username == str(name)).first():
            return str(name)
    raise ValueError("no free username")


def matches(q: str):
    """The customer a panel search means: any part of a name or contact, or the ID."""
    text = f"%{q}%"
    name = func.coalesce(User.first_name, "") + " " + func.coalesce(User.last_name, "")
    return or_(
        name.ilike(text),
        User.username.ilike(text),
        User.telegram_username.ilike(text),
        User.phone_number.ilike(text),
        cast(User.telegram_chat_id, String).ilike(text),
        cast(User.id, String) == q,
    )


def get_users(
    db: Session,
    offset: Optional[int] = None,
    limit: Optional[int] = None,
    sort: Optional[List[UserSortingOptions]] = None,
    q: str = None,
    enable: int = -1,
    is_debt: bool = False,
    return_with_count: bool = True,
    segment: Optional[UserSegment] = None,
    banned: int = -1,
    balance_min: Optional[int] = None,
    balance_max: Optional[int] = None,
    created_from: Optional[datetime] = None,
    created_to: Optional[datetime] = None,
    referral_user_id: Optional[int] = None,
    has_referrer: int = -1,
    with_accounts: bool = False,
) -> Tuple[List[User], int]:
    query = db.query(User)
    if with_accounts:
        query = query.options(selectinload(User.accounts))

    if segment:
        cond = _segment_condition(segment, datetime.utcnow())
        if cond is not None:
            query = query.filter(cond)

    if enable >= 0:
        query = query.filter(User.enable == (True if enable > 0 else False))

    if banned >= 0:
        query = query.filter(User.banned == (True if banned > 0 else False))

    if is_debt:
        query = query.filter(User.balance < 0)

    if balance_min is not None:
        query = query.filter(User.balance >= balance_min)
    if balance_max is not None:
        query = query.filter(User.balance <= balance_max)
    if created_from is not None:
        query = query.filter(User.created_at >= created_from)
    if created_to is not None:
        query = query.filter(User.created_at <= created_to)
    if referral_user_id is not None:
        query = query.filter(User.referral_user_id == referral_user_id)
    if has_referrer >= 0:
        query = query.filter(
            User.referral_user_id.isnot(None)
            if has_referrer > 0
            else User.referral_user_id.is_(None)
        )

    if q:
        # EXISTS instead of a join: a join returned one row per account and
        # inflated the total. Also lets support search by account email/uuid.
        account_match = exists().where(
            Account.user_id == User.id,
            or_(
                Account.email.ilike(f"%{q}%"),
                Account.uuid.ilike(f"%{q}%"),
                Account.user_title.ilike(f"%{q}%"),
            ),
        )
        query = query.filter(
            or_(
                matches(q),
                account_match,
            )
        )

    # Counting repeats the whole search, so skip it for callers that don't need it.
    count = query.order_by(None).count() if return_with_count else None

    if sort:
        query = query.order_by(*(opt.value for opt in sort), User.id.desc())

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    if return_with_count:
        return query.all(), count
    else:
        return query.all()


def remove_user(db: Session, db_user: User):
    # deleting would detach these rows and drop the balance without a trace
    if any(
        db.query(model.id).filter(model.user_id == db_user.id).first()
        for model in (Transaction, Payment, Order)
    ):
        raise HasHistoryError(
            "This customer has orders, payments or transactions. Disable them instead"
        )
    record(db, "customer.deleted", user_id=db_user.id, summary="Customer deleted")
    db.query(Referral).filter(
        or_(Referral.inviter_id == db_user.id, Referral.friend_id == db_user.id)
    ).delete(synchronize_session=False)
    db.delete(db_user)
    db.commit()
    return db_user


def get_user(db: Session, user_id: int) -> User:
    return db.query(User).filter(User.id == user_id).first()


def get_user_referral_count(db: Session, user_id: int) -> int:
    return db.query(User).filter(User.referral_user_id == user_id).count()


def get_user_referral_users(db: Session, user_id: int) -> List[User]:
    return db.query(User).filter(User.referral_user_id == user_id).all()


def get_user_by_telegram_chat_id(db: Session, telegram_chat_id: int):
    return db.query(User).filter(User.telegram_chat_id == telegram_chat_id).first()
