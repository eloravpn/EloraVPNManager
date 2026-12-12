import html
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src import messages
from src.club import service as club_service
from src.club.schemas import ClubScoreCreate
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.logger import logger
from src.referral.models import Referral
from src.referral.schemas import ReferralStatus
from src.referral.settings import ReferralLevel, load_settings
from src.users.models import User

# Must differ from the legacy "ReferralCampaign" key: its unique_id is a user id.
INVITER_KEY = "ReferralInviterReward"
FRIEND_KEY = "ReferralFriendBonus"


def register_referral(
    db: Session, inviter_id: int, friend_id: int
) -> Optional[Referral]:
    if inviter_id == friend_id:
        return None
    if db.query(Referral).filter(Referral.friend_id == friend_id).first():
        return None

    row = Referral(
        inviter_id=inviter_id,
        friend_id=friend_id,
        status=ReferralStatus.pending.value,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        # a concurrent registration for the same friend won the unique constraint
        db.rollback()
        return None
    return row


def points_for(levels: List[ReferralLevel], rewarded_count: int) -> int:
    points = 0
    for level in sorted(levels, key=lambda lv: lv.from_count):
        if level.from_count <= rewarded_count:
            points = level.points
    return points


def invited_count(db: Session, inviter_id: int) -> int:
    return (
        db.query(Referral)
        .filter(
            Referral.inviter_id == inviter_id,
            Referral.status.in_(
                [ReferralStatus.pending.value, ReferralStatus.rewarded.value]
            ),
        )
        .count()
    )


def rewarded_count(db: Session, inviter_id: int) -> int:
    return (
        db.query(Referral)
        .filter(
            Referral.inviter_id == inviter_id,
            Referral.status == ReferralStatus.rewarded.value,
        )
        .count()
    )


def profile_reward_info(db: Session, inviter_id: int) -> Tuple[int, int]:
    settings = load_settings(db)
    return (
        settings.friend_bonus,
        points_for(settings.levels, rewarded_count(db, inviter_id)),
    )


def _rewarded_this_month(db: Session, inviter_id: int, now: datetime) -> int:
    # rewarded_at NULL (backfilled legacy rows) never counts toward the cap
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(Referral)
        .filter(
            Referral.inviter_id == inviter_id,
            Referral.status == ReferralStatus.rewarded.value,
            Referral.rewarded_at >= month_start,
        )
        .count()
    )


def _has_qualifying_order(db: Session, friend_id: int) -> bool:
    return (
        db.query(Order)
        .filter(
            Order.user_id == friend_id,
            Order.status == OrderStatus.completed,
            Order.total - Order.total_discount_amount > 0,
        )
        .first()
        is not None
    )


def _credit(
    db: Session,
    referral: Referral,
    user_id: int,
    campaign_key: str,
    points: int,
    description: str,
) -> None:
    if points <= 0:
        return
    # a retry after a partial failure must not pay the same side twice
    if club_service.get_club_score_by_unique_id(
        db=db, unique_id=str(referral.id), campaign_key=campaign_key
    ):
        return
    db_user = db.query(User).filter(User.id == user_id).one()
    club_service.create_score(
        db=db,
        db_user=db_user,
        club_score=ClubScoreCreate(
            unique_id=str(referral.id),
            campaign_key=campaign_key,
            score=points,
            description=description,
        ),
    )


def pay_pending_referrals(db: Session, now: Optional[datetime] = None) -> int:
    now = now or datetime.utcnow()
    settings = load_settings(db)
    pending = (
        db.query(Referral)
        .filter(Referral.status == ReferralStatus.pending.value)
        .order_by(Referral.id)
        .all()
    )

    paid = 0
    for referral in pending:
        try:
            if not _has_qualifying_order(db, referral.friend_id):
                continue

            inviter_points = points_for(
                settings.levels, rewarded_count(db, referral.inviter_id)
            )
            capped = settings.monthly_cap > 0 and (
                _rewarded_this_month(db, referral.inviter_id, now)
                >= settings.monthly_cap
            )

            friend = db.query(User).filter(User.id == referral.friend_id).one()
            inviter = db.query(User).filter(User.id == referral.inviter_id).one()
            # the friend bonus is idempotent, so a capped row can be retried safely
            _credit(
                db,
                referral,
                referral.friend_id,
                FRIEND_KEY,
                settings.friend_bonus,
                messages.REFERRAL_FRIEND_BONUS_DESCRIPTION.format(
                    full_name=html.escape(inviter.full_name)
                ),
            )
            if capped:
                # stays pending: the inviter is paid on a later run, next month
                db.commit()
                continue
            _credit(
                db,
                referral,
                referral.inviter_id,
                INVITER_KEY,
                inviter_points,
                messages.REFERRAL_INVITER_REWARD_DESCRIPTION.format(
                    full_name=html.escape(friend.full_name)
                ),
            )

            referral.status = ReferralStatus.rewarded.value
            referral.rewarded_at = now
            db.commit()
            paid += 1
        except Exception as error:
            logger.error(f"Referral {referral.id} payout failed: {error}")
            db.rollback()
    return paid
