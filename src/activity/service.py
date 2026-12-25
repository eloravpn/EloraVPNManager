import math
from datetime import date, datetime
from enum import Enum
from typing import Any, List, Optional, Tuple

from sqlalchemy import func, literal, literal_column, tuple_
from sqlalchemy.orm import Session

from src.activity.actions import BOT_ACTIONS
from src.activity.actor import Actor, current
from src.activity.models import ActivityLog
from src.activity.text import clean, search_words
from src.database import GetDB
from src.logger import logger

MAX_BIGINT = 2**63 - 1
FEW = 5000  # matches that are quickly sorted


def _number(value: Any) -> Optional[int]:
    return value if value is None or abs(value) <= MAX_BIGINT else None


def _json_safe(value: Any) -> Any:
    if isinstance(value, Enum):
        value = value.value
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {clean(str(k), 200): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(item) for item in value]
    return clean(str(value), 4000)


def record(
    db: Session,
    action: str,
    *,
    user_id: Optional[int] = None,
    telegram_id: Optional[int] = None,
    order_id: Optional[int] = None,
    payment_id: Optional[int] = None,
    account_id: Optional[int] = None,
    amount: Optional[int] = None,
    result: str = "ok",
    summary: str = "",
    details: Optional[dict] = None,
    created_at: Optional[datetime] = None,
) -> None:
    """Add an entry to the caller's session. Never commits: it is saved, or rolled
    back, together with the action it describes."""
    _add(
        db,
        current(db),
        action,
        user_id=user_id,
        telegram_id=telegram_id,
        order_id=order_id,
        payment_id=payment_id,
        account_id=account_id,
        amount=amount,
        result=result,
        summary=summary,
        details=details,
        created_at=created_at,
    )


def _add(
    db: Session,
    actor: Actor,
    action: str,
    *,
    user_id=None,
    telegram_id=None,
    order_id=None,
    payment_id=None,
    account_id=None,
    amount=None,
    result="ok",
    summary="",
    details=None,
    created_at=None,
) -> None:
    # not at the top: src.config reads settings, whose service imports this module,
    # before the models that User refers to are loaded
    from src.users.models import User

    user_id, telegram_id = _number(user_id), _number(telegram_id)
    customer = None
    if user_id is not None or telegram_id is not None:
        # columns only: a loaded User would leave an old balance in the session
        with db.no_autoflush:
            customer = (
                db.query(
                    User.id,
                    User.first_name,
                    User.last_name,
                    User.telegram_username,
                    User.telegram_chat_id,
                )
                .filter(
                    User.id == user_id
                    if user_id is not None
                    else User.telegram_chat_id == telegram_id
                )
                .first()
            )
    name = username = None
    if customer is not None:
        user_id = customer.id
        telegram_id = customer.telegram_chat_id or telegram_id
        name = " ".join(filter(None, [customer.first_name, customer.last_name]))
        username = customer.telegram_username
        name = clean(name or username, 256)

    summary = clean(summary, 500)
    details = _json_safe(details) if details else None
    reason = (details or {}).get("reason")
    words = search_words(
        " ".join(str(part) for part in (summary, reason, name, username) if part)
    )
    db.add(
        ActivityLog(
            created_at=created_at or datetime.utcnow(),
            kind="bot" if action in BOT_ACTIONS else "event",
            action=action,
            actor_type=actor.type,
            actor_name=clean(actor.name, 256),
            user_id=user_id,
            user_name=name,
            telegram_id=telegram_id,
            order_id=_number(order_id),
            payment_id=_number(payment_id),
            account_id=_number(account_id),
            amount=_number(amount),
            result=result,
            summary=summary,
            details=details,
            search_text=" ".join(words),
        )
    )


def record_now(
    action: str,
    *,
    db: Optional[Session] = None,
    actor: Optional[Actor] = None,
    **fields: Any,
) -> None:
    """Save an entry by itself, for what has no save of its own: a refusal, a failure,
    a sign-in. Best effort: it never raises, so it cannot hide the first error."""
    try:
        actor = actor or current(db)
        if db is None:
            with GetDB() as own:
                _add(own, actor, action, **fields)
                own.commit()
        else:
            with Session(db.get_bind()) as own:
                _add(own, actor, action, **fields)
                own.commit()
    except Exception as error:
        # the class only: the text of a database error holds the entry's values
        logger.error(f"activity log: {action} not saved: {type(error).__name__}")


class BadCursor(ValueError):
    pass


def _read_cursor(cursor: str) -> Tuple[datetime, int]:
    try:
        created_at, _, last_id = cursor.rpartition("_")
        position = datetime.fromisoformat(created_at), int(last_id)
    except ValueError:
        raise BadCursor()
    if position[0].tzinfo is not None or not 0 < position[1] <= MAX_BIGINT:
        raise BadCursor()
    return position


def _matches(db: Session, words: List[str]) -> list:
    """Every word starts a word of the entry."""
    if db.get_bind().dialect.name == "postgresql":
        # letters and digits only (search_words), so nothing here is an operator;
        # the first expression must stay the one of ix_activity_log_search
        config = literal_column("'simple'::regconfig")
        query = " & ".join(f"{word}:*" for word in words)
        return [
            func.to_tsvector(config, ActivityLog.search_text).op("@@")(
                func.to_tsquery(config, query)
            )
        ]
    text = literal(" ") + ActivityLog.search_text
    return [text.like(f"% {word}%") for word in words]


def search(
    db: Session,
    *,
    kind: Optional[str] = None,
    action: Optional[str] = None,
    actor_type: Optional[str] = None,
    result: Optional[str] = None,
    user_id: Optional[int] = None,
    order_id: Optional[int] = None,
    payment_id: Optional[int] = None,
    account_id: Optional[int] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    q: Optional[str] = None,
    cursor: Optional[str] = None,
    limit: int = 50,
) -> Tuple[List[ActivityLog], Optional[str]]:
    """Newest first, and the cursor of the next page if there is one."""
    query = db.query(ActivityLog)
    for column, value in (
        (ActivityLog.kind, kind),
        (ActivityLog.action, action),
        (ActivityLog.actor_type, actor_type),
        (ActivityLog.result, result),
        (ActivityLog.user_id, user_id),
        (ActivityLog.order_id, order_id),
        (ActivityLog.payment_id, payment_id),
        (ActivityLog.account_id, account_id),
    ):
        if value is not None:
            query = query.filter(column == value)
    if start_date is not None:
        query = query.filter(ActivityLog.created_at >= start_date)
    if end_date is not None:
        query = query.filter(ActivityLog.created_at < end_date)
    if q:
        words = search_words(q)
        if not words:
            return [], None
        query = query.filter(*_matches(db, words))

    position = tuple_(ActivityLog.created_at, ActivityLog.id)
    if cursor:
        query = query.filter(position < tuple_(*_read_cursor(cursor)))
    if q:
        # PostgreSQL takes every word for a common one and reads the log from the newest
        # entry on: seconds for a rare word. So few matches are found first, then sorted.
        found = query.with_entities(ActivityLog.created_at, ActivityLog.id)
        found = found.limit(FEW + 1).all()
        if len(found) <= FEW:
            newest = [row.id for row in sorted(found, reverse=True)[: limit + 1]]
            query = db.query(ActivityLog).filter(ActivityLog.id.in_(newest))
    rows = (
        query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(limit + 1)
        .all()
    )
    if len(rows) <= limit:
        return rows, None
    last = rows[limit - 1]
    return rows[:limit], f"{last.created_at.isoformat()}_{last.id}"
