import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import and_, case, distinct, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.activity.changes import diff, snapshot
from src.activity.service import record
from src.auto_message.models import AutoMessage, AutoMessageSend
from src.campaign.models import Campaign
from src.commerce.models import Service
from src.discount.exc import (
    DiscountChangeNotAllowed,
    DiscountCodeTaken,
    DiscountRefused,
)
from src.discount.models import (
    DiscountCode,
    DiscountOffer,
    DiscountOfferService,
    DiscountSavedCode,
    DiscountUse,
)
from src.commerce.models import Order
from src.discount.rules import (
    Quote,
    check_customer,
    check_order,
    check_owner,
    purchase_stats,
)
from src.discount.schemas import (
    CODE_PATTERN,
    DiscountReason,
    OfferCreate,
    OfferKind,
    OfferStatus,
    OfferUpdate,
    normalize_code,
)
from src.notification.models import Notification
from src.notification.schemas import NotificationStatus
from src.users.models import User

# no 0 O 1 I L, so a code read aloud or typed from a screenshot survives
PERSONAL_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
PERSONAL_LENGTH = 8

# every OfferCreate field that is a plain column on the offer
_OFFER_FIELDS = (
    "name",
    "discount_type",
    "discount_value",
    "max_discount",
    "starts_at",
    "ends_at",
    "all_services",
    "min_order_amount",
    "max_order_amount",
    "min_total_spent",
    "max_total_spent",
    "min_purchases",
    "max_purchases",
    "min_balance",
    "max_balance",
    "min_member_days",
    "max_member_days",
    "channel",
    "stacks_with_service_discount",
    "max_uses",
    "max_uses_per_user",
    "valid_days",
)


# ---- saved codes ---------------------------------------------------------


def find_code(
    db: Session, text: str, user_id: int
) -> Tuple[DiscountCode, DiscountOffer]:
    normalized = normalize_code(text or "")
    if not re.fullmatch(CODE_PATTERN, normalized):
        raise DiscountRefused(DiscountReason.not_found)
    code = db.query(DiscountCode).filter(DiscountCode.code == normalized).first()
    offer = None if code is None else db.get(DiscountOffer, code.offer_id)
    if code is None or offer is None:
        raise DiscountRefused(DiscountReason.not_found)
    check_owner(offer, code, user_id)
    return code, offer


def save_code(db: Session, user: User, text: str) -> Tuple[DiscountCode, DiscountOffer]:
    """Remember a code for the customer. A refused code changes nothing."""
    code, offer = find_code(db, text, user.id)
    check_customer(db, offer, code, user, datetime.utcnow())
    user_id, code_id = user.id, code.id

    def note():
        record(
            db,
            "discount.code_saved",
            user_id=user_id,
            summary=f"Code of discount {offer.name} saved",
            details={"offer_id": offer.id},
        )

    row = db.get(DiscountSavedCode, user_id)
    if row is None:
        db.add(DiscountSavedCode(user_id=user_id, code_id=code_id))
    else:
        row.code_id = code_id
        row.created_at = datetime.utcnow()
    note()
    try:
        db.commit()
    except IntegrityError:
        # a second message from the same customer inserted its row first
        db.rollback()
        db.query(DiscountSavedCode).filter(DiscountSavedCode.user_id == user_id).update(
            {"code_id": code_id, "created_at": datetime.utcnow()},
            synchronize_session=False,
        )
        note()  # the rollback removed the first one
        db.commit()
    return code, offer


def saved_code(
    db: Session, user_id: int
) -> Optional[Tuple[DiscountCode, DiscountOffer]]:
    row = db.get(DiscountSavedCode, user_id)
    if row is None:
        return None
    code = db.get(DiscountCode, row.code_id)
    offer = None if code is None else db.get(DiscountOffer, code.offer_id)
    return None if offer is None else (code, offer)


def remove_saved_code(db: Session, user_id: int) -> None:
    db.query(DiscountSavedCode).filter(DiscountSavedCode.user_id == user_id).delete(
        synchronize_session=False
    )
    db.commit()


# ---- offers --------------------------------------------------------------


SERVICE_GONE = "A selected service no longer exists."


def _check_services(db: Session, data: OfferCreate) -> None:
    if data.all_services:
        return
    found = db.query(Service.id).filter(Service.id.in_(data.service_ids)).count()
    if found != len(data.service_ids):
        raise DiscountChangeNotAllowed(SERVICE_GONE)


def _set_services(db: Session, offer: DiscountOffer, data: OfferCreate) -> None:
    db.query(DiscountOfferService).filter(
        DiscountOfferService.offer_id == offer.id
    ).delete(synchronize_session=False)
    for service_id in data.service_ids:
        db.add(DiscountOfferService(offer_id=offer.id, service_id=service_id))


def _record_offer(
    db: Session, action: str, offer: DiscountOffer, changes: Optional[dict] = None
) -> None:
    record(
        db,
        action,
        summary=f"Discount {offer.name} {action.split('.')[1]}",
        details={"offer_id": offer.id, **(changes or {})},
    )


def create_offer(db: Session, data: OfferCreate, admin_username: str) -> DiscountOffer:
    _check_services(db, data)
    if data.code and db.query(DiscountCode.id).filter_by(code=data.code).first():
        raise DiscountCodeTaken
    offer = DiscountOffer(
        kind=data.kind,
        used_count=0,
        active=True,
        created_by=admin_username,
        **{field: getattr(data, field) for field in _OFFER_FIELDS},
    )
    try:
        db.add(offer)
        db.flush()
        _set_services(db, offer, data)
        if data.kind == OfferKind.shared:
            db.add(DiscountCode(offer_id=offer.id, code=data.code))
        _record_offer(db, "discount.created", offer)
        db.commit()
    except IntegrityError:
        db.rollback()
        # the code text, or a listed service deleted since the check above
        if data.code and db.query(DiscountCode.id).filter_by(code=data.code).first():
            raise DiscountCodeTaken
        raise DiscountChangeNotAllowed(SERVICE_GONE)
    return offer


def update_offer(db: Session, offer: DiscountOffer, data: OfferUpdate) -> DiscountOffer:
    if data.kind != offer.kind:
        raise DiscountChangeNotAllowed("The kind of an offer cannot change.")
    if offer.kind == OfferKind.shared:
        current = db.query(DiscountCode).filter_by(offer_id=offer.id).first()
        if current is None or data.code != current.code:
            raise DiscountChangeNotAllowed("The code of an offer cannot change.")
    _check_services(db, data)
    before = snapshot("discount", offer)
    services = sorted(
        row[0]
        for row in db.query(DiscountOfferService.service_id).filter(
            DiscountOfferService.offer_id == offer.id
        )
    )
    for field in _OFFER_FIELDS:
        setattr(offer, field, getattr(data, field))
    try:
        _set_services(db, offer, data)
        changes = diff("discount", before, offer)
        if services != sorted(data.service_ids):
            changes.setdefault("changed", {})["service_ids"] = [
                services,
                sorted(data.service_ids),
            ]
        if changes:
            _record_offer(db, "discount.edited", offer, changes)
        db.commit()
    except IntegrityError:
        # a listed service was deleted since the check above
        db.rollback()
        raise DiscountChangeNotAllowed(SERVICE_GONE)
    return offer


def set_active(db: Session, offer: DiscountOffer, active: bool) -> DiscountOffer:
    if offer.active != active:
        _record_offer(db, "discount.resumed" if active else "discount.paused", offer)
    offer.active = active
    db.commit()
    return offer


_CANNOT_DELETE = "This offer has uses or was sent in a campaign. Pause it instead."
_CANNOT_DELETE_AUTO = (
    "This offer is used by an automatic message or was sent by one. Pause it instead."
)


def _used_by_auto_message(db: Session, offer_id: int) -> bool:
    chosen = db.query(AutoMessage.kind).filter(AutoMessage.offer_id == offer_id)
    sent = (
        db.query(AutoMessageSend.id)
        .join(DiscountCode, DiscountCode.id == AutoMessageSend.code_id)
        .filter(DiscountCode.offer_id == offer_id)
    )
    return chosen.first() is not None or sent.first() is not None


def delete_offer(db: Session, offer: DiscountOffer) -> None:
    used = db.query(DiscountUse.id).filter(DiscountUse.offer_id == offer.id).first()
    sent = db.query(Campaign.id).filter(Campaign.discount_offer_id == offer.id).first()
    if used or sent:
        raise DiscountChangeNotAllowed(_CANNOT_DELETE)
    if _used_by_auto_message(db, offer.id):
        raise DiscountChangeNotAllowed(_CANNOT_DELETE_AUTO)
    code_ids = select(DiscountCode.id).where(DiscountCode.offer_id == offer.id)
    try:
        db.query(DiscountSavedCode).filter(
            DiscountSavedCode.code_id.in_(code_ids)
        ).delete(synchronize_session=False)
        db.query(DiscountCode).filter(DiscountCode.offer_id == offer.id).delete(
            synchronize_session=False
        )
        db.query(DiscountOfferService).filter(
            DiscountOfferService.offer_id == offer.id
        ).delete(synchronize_session=False)
        _record_offer(db, "discount.deleted", offer)
        db.delete(offer)
        db.commit()
    except IntegrityError:
        # a use or a campaign appeared since the check above
        db.rollback()
        raise DiscountChangeNotAllowed(_CANNOT_DELETE)


def offer_status(offer: DiscountOffer, now: datetime) -> OfferStatus:
    if not offer.active:
        return OfferStatus.paused
    if offer.ends_at is not None and now >= offer.ends_at:
        return OfferStatus.ended
    if offer.max_uses is not None and (offer.used_count or 0) >= offer.max_uses:
        return OfferStatus.used_up
    if offer.starts_at is not None and now < offer.starts_at:
        return OfferStatus.scheduled
    return OfferStatus.active


# ---- personal codes ------------------------------------------------------


def _random_code() -> str:
    return "".join(secrets.choice(PERSONAL_ALPHABET) for _ in range(PERSONAL_LENGTH))


def issue_codes(
    db: Session,
    offer: DiscountOffer,
    user_ids: List[int],
    campaign_id: Optional[int] = None,
) -> Dict[int, str]:
    """One new single-use code per customer. Flushes, never commits."""
    if offer.kind != OfferKind.personal:
        raise ValueError("only a personal offer issues codes")
    # only valid_days here: the offer's own end is applied at use time, so an
    # admin who extends the offer also extends codes already sent
    expires_at = None
    if offer.valid_days:
        expires_at = datetime.utcnow() + timedelta(days=offer.valid_days)

    texts = _unused_texts(db, len(user_ids))
    issued = dict(zip(user_ids, texts))
    db.add_all(
        DiscountCode(
            offer_id=offer.id,
            code=text,
            user_id=user_id,
            campaign_id=campaign_id,
            expires_at=expires_at,
        )
        for user_id, text in issued.items()
    )
    db.flush()
    return issued


def _unused_texts(db: Session, count: int) -> List[str]:
    """`count` different code texts that no code uses yet, in few queries."""
    texts: List[str] = []
    seen = set()
    while len(texts) < count:
        batch = []
        while len(texts) + len(batch) < count:
            text = _random_code()
            if text not in seen:
                seen.add(text)
                batch.append(text)
        clashes = set()
        for start in range(0, len(batch), 500):  # SQLite caps query parameters
            chunk = batch[start : start + 500]
            clashes.update(
                row[0]
                for row in db.query(DiscountCode.code).filter(
                    DiscountCode.code.in_(chunk)
                )
            )
        texts.extend(text for text in batch if text not in clashes)
    return texts


# ---- paying with a code --------------------------------------------------


@dataclass
class Claim:
    offer: DiscountOffer
    code: DiscountCode
    quote: Quote
    first_purchase: bool


def claim(
    db: Session,
    user: User,
    service: Service,
    code_id: int,
    channel_ok: Optional[bool],
) -> Claim:
    """Lock the customer, check the code again, take one use. Never commits.

    The caller's transaction rolls everything back if payment then fails.
    """
    # FOR NO KEY UPDATE: two purchases by one customer run one after the other,
    # while campaigns inserting rows that point at this customer are not held up.
    # populate_existing also gives `user` the balance as of the lock.
    locked = (
        db.query(User)
        .filter(User.id == user.id)
        .populate_existing()
        .with_for_update(key_share=True)
        .one()
    )
    code = db.get(DiscountCode, code_id, populate_existing=True)
    offer = (
        None
        if code is None
        else db.get(DiscountOffer, code.offer_id, populate_existing=True)
    )
    if code is None or offer is None:
        raise DiscountRefused(DiscountReason.not_found)

    quote = check_order(db, offer, code, locked, service, channel_ok, datetime.utcnow())
    first_purchase = purchase_stats(db, locked.id)[0] == 0

    # this UPDATE decides; the check above only gives the better reason
    taken = db.execute(
        update(DiscountOffer)
        .where(
            DiscountOffer.id == offer.id,
            DiscountOffer.active.is_(True),
            or_(
                DiscountOffer.max_uses.is_(None),
                DiscountOffer.used_count < DiscountOffer.max_uses,
            ),
        )
        .values(used_count=DiscountOffer.used_count + 1)
        .execution_options(synchronize_session=False)
    ).rowcount
    if taken != 1:
        raise DiscountRefused(DiscountReason.used_up, offer)
    return Claim(offer, code, quote, first_purchase)


def record_use(db: Session, claim: Claim, user: User, order: Order) -> None:
    """Write the use and clear the saved code. Flushes only: the payment commits."""
    quote = claim.quote
    db.add(
        DiscountUse(
            offer_id=claim.offer.id,
            code_id=claim.code.id,
            user_id=user.id,
            order_id=order.id,
            gross=quote.gross,
            service_discount=quote.service_discount,
            code_discount=quote.code_discount,
            paid=(order.total or 0) - (order.total_discount_amount or 0),
            first_purchase=claim.first_purchase,
        )
    )
    # a different saved code stays: the customer may have saved another since
    db.query(DiscountSavedCode).filter(
        DiscountSavedCode.user_id == user.id,
        DiscountSavedCode.code_id == claim.code.id,
    ).delete(synchronize_session=False)
    db.flush()


def return_use(db: Session, order: Order) -> Optional[str]:
    """Give a canceled order's code back. Returns its text if it works again.

    Flushes only: the cancel commits.
    """
    use = db.query(DiscountUse).filter(DiscountUse.order_id == order.id).first()
    if use is None:
        return None
    # customer first, then offer: the order `claim` locks them in
    user = (
        db.query(User)
        .filter(User.id == use.user_id)
        .populate_existing()
        .with_for_update(key_share=True)
        .first()
    )
    returned = db.execute(
        update(DiscountUse)
        .where(DiscountUse.id == use.id, DiscountUse.returned_at.is_(None))
        .values(returned_at=datetime.utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    if returned != 1:
        return None
    db.execute(
        update(DiscountOffer)
        .where(DiscountOffer.id == use.offer_id, DiscountOffer.used_count > 0)
        .values(used_count=DiscountOffer.used_count - 1)
        .execution_options(synchronize_session=False)
    )
    code = db.get(DiscountCode, use.code_id)
    offer = db.get(DiscountOffer, use.offer_id, populate_existing=True)
    if user is None or code is None or offer is None:
        return None
    try:
        check_customer(db, offer, code, user, datetime.utcnow())
    except DiscountRefused:
        return None
    return code.code


# ---- reports -------------------------------------------------------------
# Every figure counts rows of discount_use, which keep their own copy of the
# amounts: a deleted order or customer leaves the use (and its totals) intact.
# A use returned by a canceled order is left out everywhere.


def _offer_dict(offer: DiscountOffer, now: datetime) -> dict:
    row = {c.key: getattr(offer, c.key) for c in DiscountOffer.__table__.columns}
    row["status"] = offer_status(offer, now)
    return row


def offer_rows(db: Session, offers: List[DiscountOffer], now: datetime) -> List[dict]:
    """List rows for a page of offers: three queries, however many offers.

    uses = number of paid orders that used the offer, sales = what customers paid
    for them, cost = what the codes took off the price.
    """
    ids = [offer.id for offer in offers]
    if not ids:
        return []
    totals = {
        offer_id: (uses, sales, cost)
        for offer_id, uses, sales, cost in db.query(
            DiscountUse.offer_id,
            func.count(DiscountUse.id),
            func.coalesce(func.sum(DiscountUse.paid), 0),
            func.coalesce(func.sum(DiscountUse.code_discount), 0),
        )
        .filter(DiscountUse.offer_id.in_(ids), DiscountUse.returned_at.is_(None))
        .group_by(DiscountUse.offer_id)
    }
    # a shared offer has exactly one code; a personal one has none worth listing
    codes = dict(
        db.query(DiscountCode.offer_id, DiscountCode.code)
        .join(DiscountOffer, DiscountOffer.id == DiscountCode.offer_id)
        .filter(DiscountCode.offer_id.in_(ids), DiscountOffer.kind == OfferKind.shared)
    )
    services: Dict[int, List[int]] = {}
    for offer_id, service_id in db.query(
        DiscountOfferService.offer_id, DiscountOfferService.service_id
    ).filter(DiscountOfferService.offer_id.in_(ids)):
        services.setdefault(offer_id, []).append(service_id)

    rows = []
    for offer in offers:
        row = _offer_dict(offer, now)
        row["code"] = codes.get(offer.id)
        row["service_ids"] = sorted(services.get(offer.id, []))
        row["uses"], row["sales"], row["cost"] = totals.get(offer.id, (0, 0, 0))
        rows.append(row)
    return rows


def list_offers(
    db: Session, offset: int, limit: int, now: datetime, q: Optional[str] = None
) -> Tuple[List[dict], int]:
    """q matches the offer name or any of its codes (personal ones too), as plain text."""
    query = db.query(DiscountOffer)
    q = (q or "").strip()
    if q:
        like = (
            "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        )
        query = query.filter(
            or_(
                DiscountOffer.name.ilike(like, escape="\\"),
                exists().where(
                    DiscountCode.offer_id == DiscountOffer.id,
                    DiscountCode.code.ilike(like, escape="\\"),
                ),
            )
        )
    total = query.with_entities(func.count(DiscountOffer.id)).scalar()
    offers = query.order_by(DiscountOffer.id.desc()).offset(offset).limit(limit).all()
    return offer_rows(db, offers, now), total


def usable_offers(db: Session, now: datetime) -> List[dict]:
    """Active and scheduled offers, for the campaign picker."""
    offers = (
        db.query(DiscountOffer)
        .filter(
            DiscountOffer.active.is_(True),
            or_(DiscountOffer.ends_at.is_(None), DiscountOffer.ends_at > now),
        )
        .order_by(DiscountOffer.id.desc())
        .all()
    )
    offers = [
        o
        for o in offers
        if offer_status(o, now) in (OfferStatus.active, OfferStatus.scheduled)
    ]
    return offer_rows(db, offers, now)


def offer_results(db: Session, offer: DiscountOffer) -> dict:
    """What an offer did, all time.

    uses: orders paid with it. customers: different customers among them (a
    deleted customer is not counted). first_time_buyers: uses that were the
    customer's first purchase. gross: list price of those orders. code_discount:
    what the code took off. paid: what customers paid. codes_sent / codes_used_percent
    (personal offers): codes whose message reached the customer, and the share of
    those that were used; None for shared offers.
    """
    uses, customers, first, gross, discount, paid = (
        db.query(
            func.count(DiscountUse.id),
            func.count(distinct(DiscountUse.user_id)),
            func.coalesce(
                func.sum(case((DiscountUse.first_purchase.is_(True), 1), else_=0)), 0
            ),
            func.coalesce(func.sum(DiscountUse.gross), 0),
            func.coalesce(func.sum(DiscountUse.code_discount), 0),
            func.coalesce(func.sum(DiscountUse.paid), 0),
        )
        .filter(DiscountUse.offer_id == offer.id, DiscountUse.returned_at.is_(None))
        .one()
    )

    result = {
        "uses": uses,
        "customers": customers,
        "first_time_buyers": int(first),
        "gross": int(gross),
        "code_discount": int(discount),
        "paid": int(paid),
        "codes_sent": None,
        "codes_used_percent": None,
    }
    if offer.kind == OfferKind.personal:
        by_campaign = exists().where(
            Notification.campaign_id == DiscountCode.campaign_id,
            Notification.user_id == DiscountCode.user_id,
            Notification.status == NotificationStatus.sent,
        )
        by_auto_message = exists().where(
            AutoMessageSend.code_id == DiscountCode.id,
            AutoMessageSend.notification_id == Notification.id,
            Notification.status == NotificationStatus.sent,
        )
        sent_code = and_(
            DiscountCode.offer_id == offer.id, or_(by_campaign, by_auto_message)
        )
        sent = db.query(func.count(DiscountCode.id)).filter(sent_code).scalar()
        used = (
            db.query(func.count(DiscountCode.id))
            .filter(
                sent_code,
                exists().where(
                    DiscountUse.code_id == DiscountCode.id,
                    DiscountUse.returned_at.is_(None),
                ),
            )
            .scalar()
        )
        result["codes_sent"] = sent
        result["codes_used_percent"] = round(100 * used / sent, 1) if sent else 0
    return result


def offer_uses(
    db: Session, offer_id: int, offset: int, limit: int
) -> Tuple[List[dict], int]:
    """Uses, newest first. A deleted order, service or customer leaves empty fields."""
    total = (
        db.query(func.count(DiscountUse.id))
        .filter(DiscountUse.offer_id == offer_id, DiscountUse.returned_at.is_(None))
        .scalar()
    )
    query = (
        db.query(
            DiscountUse,
            DiscountCode.code,
            User.username,
            User.first_name,
            User.last_name,
            Service.name,
        )
        .join(DiscountCode, DiscountCode.id == DiscountUse.code_id)
        .outerjoin(User, User.id == DiscountUse.user_id)
        .outerjoin(Order, Order.id == DiscountUse.order_id)
        .outerjoin(Service, Service.id == Order.service_id)
        .filter(DiscountUse.offer_id == offer_id, DiscountUse.returned_at.is_(None))
        .order_by(DiscountUse.created_at.desc(), DiscountUse.id.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = []
    for use, code, username, first_name, last_name, service_name in query:
        name = " ".join(filter(None, [first_name, last_name])) or username
        rows.append(
            {
                "id": use.id,
                "created_at": use.created_at,
                "user_id": use.user_id,
                "customer": name,
                "order_id": use.order_id,
                "service": service_name,
                "code": code,
                "gross": use.gross,
                "service_discount": use.service_discount,
                "code_discount": use.code_discount,
                "paid": use.paid,
                "first_purchase": use.first_purchase,
            }
        )
    return rows, total
