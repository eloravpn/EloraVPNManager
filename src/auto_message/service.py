"""Settings, sending and results of the automatic messages.

Does not import the bot at module level: the jobs deliver what is queued here.
"""

import html
from datetime import datetime, timedelta
from html.parser import HTMLParser
from types import SimpleNamespace
from typing import List, Optional, Set

from sqlalchemy import and_, case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.accounts.models import Account
from src.activity.changes import diff, snapshot
from src.activity.service import record
from src import config
from src.auto_message.audience import (
    RENEW_MAX_DAYS,
    WIN_BACK_REPEAT_DEFAULT,
    Match,
    matches,
)
from src.auto_message.models import AutoMessage, AutoMessageSend
from src.auto_message.schemas import AutoMessageKind
from src.campaign.schemas import (
    CODE_MAX,
    CODE_PLACEHOLDER,
    ESCAPED_NAME_MAX,
    NAME_UNITS,
    PLACEHOLDER,
    TEXT_LIMIT,
    visible_length,
)
from src.campaign.service import deliver_to_admin, fill_code, render_message
from src.discount import service as discount_service
from src.discount.exc import DiscountRefused
from src.discount.models import DiscountCode, DiscountOffer, DiscountUse
from src.discount.rules import check_customer
from src.discount.schemas import OfferKind, OfferStatus
from src.exc import EloraApplicationError
from src.logger import logger
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus, NotificationType
from src.users.models import User
from src.utils.telebot import KeyboardFactory

issue_codes = discount_service.issue_codes  # patched by tests

USE_LABEL = "🎟 استفاده از کد تخفیف"
RENEW_LABEL = "🔄 تمدید با کد تخفیف"
SERVICE_NAME_MAX = 64


def render(
    setting: AutoMessage, match: Match, first_name: Optional[str], code: str
) -> str:
    """The code, days and service first; the customer's own name last, so it is
    never searched for placeholders."""
    text = fill_code(setting.message, code)
    if match.days_left is not None:
        text = text.replace("{days_left}", str(match.days_left))
    if match.service_name is not None:
        name = html.escape(match.service_name[:SERVICE_NAME_MAX])
        text = text.replace("{service_name}", name)
    return render_message(text, first_name)


def keyboard_for(match: Match, code: str) -> list:
    if match.account_id is not None:
        button = {
            "text": RENEW_LABEL,
            "callback_data": f"dc:renew:{match.account_id}:{code}",
        }
    else:
        button = {"text": USE_LABEL, "callback_data": f"dc:use:{code}"}
    return [[button]]


def _sent_last_24h(db: Session, kind: AutoMessageKind, utc: datetime) -> int:
    return (
        db.query(func.count(AutoMessageSend.id))
        .filter(
            AutoMessageSend.kind == kind,
            AutoMessageSend.created_at >= utc - timedelta(hours=24),
        )
        .scalar()
    )


def _usable_offer(
    db: Session, setting: AutoMessage, utc: datetime
) -> Optional[DiscountOffer]:
    """The setting's offer as it is in the database now, if it can send."""
    if setting.offer_id is None:
        return None
    offer = db.get(DiscountOffer, setting.offer_id, populate_existing=True)
    if offer is None or offer.kind != OfferKind.personal:
        return None
    if discount_service.offer_status(offer, utc) != OfferStatus.active:
        return None
    return offer


def run(
    db: Session,
    kind: AutoMessageKind,
    now: Optional[datetime] = None,
    utc_now: Optional[datetime] = None,
) -> int:
    """Queue this kind's messages. Returns how many.

    `now` is the clock the audience works on: server local time for renew_early
    (the clock `expired_at` is written with), UTC for the others. Everything kept
    in the database (offer dates, the log) is UTC: `utc_now`, which is `now`
    itself for the kinds that run on UTC.
    """
    kind = AutoMessageKind(kind)
    if now is None:
        now = (
            datetime.now() if kind == AutoMessageKind.renew_early else datetime.utcnow()
        )
    if utc_now is None and kind != AutoMessageKind.renew_early:
        utc_now = now

    def utc() -> datetime:
        return utc_now or datetime.utcnow()

    setting = db.get(AutoMessage, kind, populate_existing=True)
    if setting is None or not setting.enabled:
        return 0
    if _usable_offer(db, setting, utc()) is None:
        return 0

    # shortcut: the limit is read once per run, so two processes running at the
    # same moment could together send up to twice the limit; the log's unique key
    # still stops double sends. Upgrade with a row lock on the setting if needed.
    remaining = setting.daily_limit - _sent_last_24h(db, kind, utc())
    if remaining <= 0:
        return 0

    sent = 0
    for match in matches(db, setting, now):
        if remaining <= 0:
            break
        # re-read both: an admin may have switched it off, or the offer ended
        setting = db.get(AutoMessage, kind, populate_existing=True)
        if setting is None or not setting.enabled:
            break
        offer = _usable_offer(db, setting, utc())
        if offer is None:
            break
        if _send_one(db, setting, offer, match, utc()):
            sent += 1
            remaining -= 1
    return sent


def _send_one(
    db: Session,
    setting: AutoMessage,
    offer: DiscountOffer,
    match: Match,
    utc: datetime,
) -> bool:
    kind = setting.kind
    user = db.get(User, match.user_id)
    if user is None:
        return False
    try:
        # never added to the session: it only carries the owner for the check
        draft = DiscountCode(offer_id=offer.id, user_id=user.id)
        check_customer(db, offer, draft, user, utc)
    except DiscountRefused:
        return False

    user_id, first_name = user.id, user.first_name
    created: list = []
    try:
        text = issue_codes(db, offer, [user_id])[user_id]
        code = db.query(DiscountCode).filter(DiscountCode.code == text).one()
        created.append(code)
        notification = Notification(
            user_id=user_id,
            type=NotificationType.general,
            level=0,
            status=NotificationStatus.pending,
            approve=True,
            message=render(setting, match, first_name, code.code),
            keyboard=keyboard_for(match, code.code),
        )
        db.add(notification)
        created.append(notification)
        db.flush()
        db.add(
            AutoMessageSend(
                kind=kind,
                user_id=user_id,
                occasion=match.occasion,
                code_id=code.id,
                notification_id=notification.id,
                created_at=utc,
            )
        )
        db.flush()  # the unique key decides here
        db.commit()
        return True
    except IntegrityError:
        # another run sent this occasion first: this customer is rolled back
        _rollback(db, created)
        logger.warning(f"auto message {kind.value}: {match.occasion} already sent")
    except Exception as error:
        _rollback(db, created)
        # a database error's own text holds the message and the live code
        reason = getattr(error, "orig", None) or error
        logger.error(f"auto message {kind.value} for user {user_id}: {reason!r}")
    return False


def _rollback(db: Session, created: list) -> None:
    db.rollback()
    # rows rolled back may stay in the session's identity map, and a later
    # insert can be given the same id (SQLite reuses them): drop them
    for row in created:
        if row in db:
            db.expunge(row)


def covered_accounts(db: Session, now: datetime) -> Set[int]:
    """Accounts whose current end date already got a renew_early message."""
    sends = (
        db.query(AutoMessageSend.occasion)
        .outerjoin(Notification, Notification.id == AutoMessageSend.notification_id)
        .filter(
            AutoMessageSend.kind == AutoMessageKind.renew_early,
            AutoMessageSend.created_at >= now - timedelta(days=RENEW_MAX_DAYS + 2),
            # a message that failed to reach the customer covers nothing: the
            # plain reminder goes out (the log still stops a second code)
            or_(
                Notification.status.is_(None),
                Notification.status != NotificationStatus.failed,
            ),
        )
        .all()
    )
    occasions = {occasion for (occasion,) in sends}
    ids = set()
    for occasion in occasions:
        head = occasion.split(":", 1)[0]
        if head.isdigit():
            ids.add(int(head))
    covered: Set[int] = set()
    ids_list = sorted(ids)
    for start in range(0, len(ids_list), 500):  # SQLite caps query parameters
        chunk = ids_list[start : start + 500]
        for account_id, expired_at in db.query(Account.id, Account.expired_at).filter(
            Account.id.in_(chunk), Account.expired_at.isnot(None)
        ):
            if f"{account_id}:{expired_at:%Y%m%d%H%M%S}" in occasions:
                covered.add(account_id)
    return covered


# ---- settings, results and the test message (the admin API) ---------------

DAYS_RANGE = {
    AutoMessageKind.renew_early: (3, 14),
    AutoMessageKind.test_to_paid: (0, 14),
    AutoMessageKind.win_back: (7, 365),
}
REPEAT_RANGE = (30, 365)
LIMIT_RANGE = (1, 1000)
ORDER = [
    AutoMessageKind.renew_early,
    AutoMessageKind.test_to_paid,
    AutoMessageKind.win_back,
]
RENEW_ONLY = ("{service_name}", "{days_left}")
SAMPLE_CODE = "SAMPLE-CODE"
SAMPLE_SERVICE = "Sample service"


class AutoMessageError(EloraApplicationError):
    """The admin asked for something that cannot be saved. Maps to HTTP 400."""


_TG_TAGS = {
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "code", "pre",
    "a", "span", "tg-spoiler", "blockquote", "tg-emoji",
}  # fmt: skip


class _TelegramHtml(HTMLParser):
    """Raises AutoMessageError for anything Telegram would refuse to send."""

    def __init__(self):
        super().__init__(convert_charrefs=False)  # &lt; stays escaped
        self.open = []

    def handle_starttag(self, tag, attrs):
        if tag not in _TG_TAGS:
            raise AutoMessageError(f"The tag <{tag}> is not supported by Telegram")
        for name, value in attrs:
            if "{" in (value or "") or "{" in name:
                raise AutoMessageError("Placeholders cannot be used inside a tag")
        names = dict(attrs)
        if tag == "a" and not names.get("href"):
            raise AutoMessageError("A link <a> needs an href")
        if tag == "span" and names.get("class") != "tg-spoiler":
            raise AutoMessageError('Only <span class="tg-spoiler"> is supported')
        self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        raise AutoMessageError(f"The tag <{tag}/> must be written with a closing tag")

    def handle_endtag(self, tag):
        if not self.open or self.open[-1] != tag:
            raise AutoMessageError(f"The closing tag </{tag}> does not match")
        self.open.pop()

    def handle_data(self, data):
        if "<" in data:
            raise AutoMessageError("A stray < in the text: write it as &lt;")

    def handle_comment(self, data):
        raise AutoMessageError("Comments are not supported")

    def handle_decl(self, decl):
        raise AutoMessageError("Declarations are not supported")

    def handle_pi(self, data):
        raise AutoMessageError("Declarations are not supported")

    def unknown_decl(self, data):
        raise AutoMessageError("Declarations are not supported")


def _check_html(message: str) -> None:
    parser = _TelegramHtml()
    parser.feed(message)
    # an unfinished tag waits here; newer Pythons drop it silently in close().
    # "</>" is ignored by every version
    if "<" in parser.rawdata or "</>" in message:
        raise AutoMessageError("A stray < in the text: write it as &lt;")
    parser.close()
    if parser.open:
        raise AutoMessageError(f"The tag <{parser.open[-1]}> is never closed")


def validate_message(kind: AutoMessageKind, message: str) -> None:
    if CODE_PLACEHOLDER not in message:
        raise AutoMessageError(f"The message must contain {CODE_PLACEHOLDER}")
    if kind != AutoMessageKind.renew_early:
        for placeholder in RENEW_ONLY:
            if placeholder in message:
                raise AutoMessageError(
                    f"{placeholder} can only be used in the renewal reminder"
                )
    _check_html(message)
    names = message.count(PLACEHOLDER)
    codes = message.count(CODE_PLACEHOLDER)
    services = message.count("{service_name}")
    days = message.count("{days_left}")
    # the longest each placeholder can get: the name is cut to 32 and escaped
    # (up to 6 characters each), the service name to 64
    raw = (
        len(message)
        + names * (ESCAPED_NAME_MAX - len(PLACEHOLDER))
        + codes * (CODE_MAX - len(CODE_PLACEHOLDER))
        + services * (SERVICE_NAME_MAX * 6 - len("{service_name}"))
        + days * (2 - len("{days_left}"))
    )
    if raw > TEXT_LIMIT:
        raise AutoMessageError(f"The message is longer than {TEXT_LIMIT} characters")
    # the placeholder text itself still counts: a little strict, never too loose
    visible = (
        visible_length(message)
        + names * NAME_UNITS
        + codes * CODE_MAX
        + services * SERVICE_NAME_MAX * 2
        + days * 2
    )
    if visible > TEXT_LIMIT:
        raise AutoMessageError(
            f"The message is longer than {TEXT_LIMIT} visible characters"
        )


def _check_range(label: str, value: int, bounds) -> None:
    low, high = bounds
    if not low <= value <= high:
        raise AutoMessageError(f"{label} must be between {low} and {high}")


def _chosen_offer(db: Session, offer_id: Optional[int]) -> Optional[DiscountOffer]:
    if offer_id is None:
        return None
    offer = db.get(DiscountOffer, offer_id)
    if offer is None:
        raise AutoMessageError("The discount offer does not exist")
    if offer.kind != OfferKind.personal:
        raise AutoMessageError(
            "Choose a personal offer: a shared offer has one code for everyone"
        )
    return offer


def _get_setting(db: Session, kind: AutoMessageKind) -> AutoMessage:
    setting = db.get(AutoMessage, kind)
    if setting is None:
        raise AutoMessageError("This automatic message is not set up")
    return setting


def update_setting(
    db: Session, kind: AutoMessageKind, data, admin_username: str
) -> AutoMessage:
    setting = _get_setting(db, kind)
    _check_range("Days", data.days, DAYS_RANGE[kind])
    _check_range("Daily limit", data.daily_limit, LIMIT_RANGE)
    repeat_days = None
    if kind == AutoMessageKind.win_back:
        repeat_days = (
            data.repeat_days
            if data.repeat_days is not None
            else WIN_BACK_REPEAT_DEFAULT
        )
        _check_range("Repeat after days", repeat_days, REPEAT_RANGE)
    validate_message(kind, data.message)
    offer = _chosen_offer(db, data.offer_id)

    # Only turning on, or changing the offer of one that is on, needs a usable
    # offer: text edits and switching off must work after the offer has ended.
    if data.enabled and (not setting.enabled or data.offer_id != setting.offer_id):
        if offer is None:
            raise AutoMessageError("Choose a discount offer before switching on")
        status = discount_service.offer_status(offer, datetime.utcnow())
        if status not in (OfferStatus.active, OfferStatus.scheduled):
            raise AutoMessageError(f"The discount offer cannot be used: {status.value}")
        if kind == AutoMessageKind.test_to_paid and not config.TEST_SERVICE_ID:
            raise AutoMessageError("No free test service is set up")

    before = snapshot("auto_message", setting)
    setting.enabled = data.enabled
    setting.offer_id = data.offer_id
    setting.days = data.days
    setting.repeat_days = repeat_days
    setting.daily_limit = data.daily_limit
    setting.message = data.message
    setting.modified_by = admin_username
    changes = diff("auto_message", before, setting)
    if changes:
        record(
            db,
            "auto_message.edited",
            summary=f"Automatic message {kind.value} edited",
            details={"kind": kind.value, **changes},
        )
    db.commit()
    return setting


def blocked_reason(
    setting: AutoMessage, offer: Optional[DiscountOffer], utc: datetime
) -> Optional[str]:
    """Why this message cannot send right now, in a sentence; None when it can."""
    if setting.kind == AutoMessageKind.test_to_paid and not config.TEST_SERVICE_ID:
        return "No free test service is set up."
    if setting.offer_id is None:
        return "No discount offer is chosen."
    if offer is None:
        return "The chosen discount offer no longer exists."
    if offer.kind != OfferKind.personal:
        return "The chosen discount offer is not a personal one."
    status = discount_service.offer_status(offer, utc)
    return {
        OfferStatus.paused: "The discount offer is paused.",
        OfferStatus.ended: "The discount offer has ended.",
        OfferStatus.used_up: "The discount offer is used up.",
        OfferStatus.scheduled: "The discount offer has not started yet.",
    }.get(status)


def _result_sets(db: Session, utc: datetime) -> dict:
    """{kind: {"last_30_days": {...}, "all_time": {...}}} in two queries."""
    cut = utc - timedelta(days=30)
    recent = AutoMessageSend.created_at >= cut
    delivered = and_(
        AutoMessageSend.notification_id == Notification.id,
        Notification.status == NotificationStatus.sent,
    )

    def blank():
        return {"sent": 0, "used": 0, "sales": 0, "cost": 0}

    out = {
        kind: {"last_30_days": blank(), "all_time": blank()} for kind in AutoMessageKind
    }
    sent = (
        db.query(
            AutoMessageSend.kind,
            func.count(AutoMessageSend.id),
            func.coalesce(func.sum(case((recent, 1), else_=0)), 0),
        )
        .join(Notification, delivered)
        .group_by(AutoMessageSend.kind)
    )
    for kind, total, last in sent:
        out[kind]["all_time"]["sent"] = int(total)
        out[kind]["last_30_days"]["sent"] = int(last)
    uses = (
        db.query(
            AutoMessageSend.kind,
            func.count(DiscountUse.id),
            func.coalesce(func.sum(DiscountUse.paid), 0),
            func.coalesce(func.sum(DiscountUse.code_discount), 0),
            func.coalesce(func.sum(case((recent, 1), else_=0)), 0),
            func.coalesce(func.sum(case((recent, DiscountUse.paid), else_=0)), 0),
            func.coalesce(
                func.sum(case((recent, DiscountUse.code_discount), else_=0)), 0
            ),
        )
        .join(Notification, delivered)
        .join(
            DiscountUse,
            and_(
                DiscountUse.code_id == AutoMessageSend.code_id,
                DiscountUse.returned_at.is_(None),
            ),
        )
        .group_by(AutoMessageSend.kind)
    )
    for kind, used, sales, cost, used30, sales30, cost30 in uses:
        out[kind]["all_time"].update(used=int(used), sales=int(sales), cost=int(cost))
        out[kind]["last_30_days"].update(
            used=int(used30), sales=int(sales30), cost=int(cost30)
        )
    return out


def overview(db: Session) -> dict:
    """Everything the admin page shows, for the three messages."""
    utc = datetime.utcnow()
    local = datetime.now()  # expired_at is written on this clock
    results = _result_sets(db, utc)
    messages = []
    for kind in ORDER:
        setting = _get_setting(db, kind)
        offer = db.get(DiscountOffer, setting.offer_id) if setting.offer_id else None
        clock = local if kind == AutoMessageKind.renew_early else utc
        messages.append(
            dict(
                kind=kind,
                enabled=setting.enabled,
                offer_id=setting.offer_id,
                offer_name=None if offer is None else offer.name,
                # only what check_customer skips customers for when sending
                offer_has_customer_rules=offer is not None
                and any(
                    value is not None
                    for value in (
                        offer.min_purchases,
                        offer.max_purchases,
                        offer.min_total_spent,
                        offer.max_total_spent,
                        offer.min_member_days,
                        offer.max_member_days,
                    )
                ),
                offer_has_end=offer is not None
                and (offer.ends_at is not None or offer.valid_days is not None),
                days=setting.days,
                repeat_days=setting.repeat_days,
                daily_limit=setting.daily_limit,
                message=setting.message,
                modified_by=setting.modified_by,
                blocked_reason=blocked_reason(setting, offer, utc),
                matching=len(matches(db, setting, clock)),
                results=results[kind],
            )
        )
    return {
        "messages": messages,
        "jobs_enabled": config.ENABLE_NOTIFICATION_JOBS,
        "has_test_service": bool(config.TEST_SERVICE_ID),
    }


def send_test(
    db: Session,
    kind: AutoMessageKind,
    message: str,
    offer_id: Optional[int],
    chat_id: Optional[int] = None,
) -> Optional[str]:
    """Show the admin how the message looks. Creates nothing; needs no saved
    setting, switch or usable offer. Returns an error text, or None."""
    validate_message(kind, message)
    _chosen_offer(db, offer_id)
    days = DAYS_RANGE[kind][0]
    setting = db.get(AutoMessage, kind)
    if setting is not None:
        days = max(setting.days, 1)
    renew = kind == AutoMessageKind.renew_early
    sample = Match(
        user_id=0,
        occasion="",
        service_name=SAMPLE_SERVICE if renew else None,
        days_left=days if renew else None,
    )
    text = render(SimpleNamespace(message=message), sample, "Admin", SAMPLE_CODE)
    keyboard = keyboard_for(sample, SAMPLE_CODE)  # dc:use: never a real renewal
    if renew:
        keyboard[0][0]["text"] = RENEW_LABEL
    return deliver_to_admin(chat_id, text, KeyboardFactory.from_json_string(keyboard))
