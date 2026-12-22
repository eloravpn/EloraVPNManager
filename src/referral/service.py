import html
from datetime import datetime
from typing import Callable, List, Optional, Tuple

from sqlalchemy import or_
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


def level_for(levels: List[ReferralLevel], rewarded_count: int) -> ReferralLevel:
    # settings guarantee ascending levels that start at 0
    return [level for level in levels if level.from_count <= rewarded_count][-1]


def points_for(levels: List[ReferralLevel], rewarded_count: int) -> int:
    return level_for(levels, rewarded_count).points


def invited_count(db: Session, inviter_id: int) -> int:
    # every status: backfilled legacy referrals are invites too (level uses rewarded only)
    return db.query(Referral).filter(Referral.inviter_id == inviter_id).count()


def rewarded_count(db: Session, inviter_id: int) -> int:
    # rewarded_at marks a paid inviter; the row stays pending while the friend is owed
    return (
        db.query(Referral)
        .filter(
            Referral.inviter_id == inviter_id,
            or_(
                Referral.status == ReferralStatus.rewarded.value,
                Referral.rewarded_at.isnot(None),
            ),
        )
        .count()
    )


def profile_reward_info(db: Session, inviter_id: int) -> Tuple[int, int, str, str]:
    """Friend bonus, inviter points, then when each of the two is paid."""
    settings = load_settings(db)
    level = level_for(settings.levels, rewarded_count(db, inviter_id))
    return (settings.friend_bonus, level.points, settings.friend_pay_on, level.pay_on)


def _rewarded_this_month(db: Session, inviter_id: int, now: datetime) -> int:
    # rewarded_at NULL (backfilled legacy rows) never counts toward the cap
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(Referral)
        .filter(
            Referral.inviter_id == inviter_id,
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
            Order.total - Order.total_discount_amount - Order.refunded_amount > 0,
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


def pay_pending_referrals(
    db: Session,
    now: Optional[datetime] = None,
    is_joined: Callable[[User], bool] = lambda friend: False,
) -> int:
    """Pay every side that is due; returns how many inviters were paid."""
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
            level = level_for(settings.levels, rewarded_count(db, referral.inviter_id))
            inviter_owed = referral.rewarded_at is None
            friend_owed = settings.friend_bonus > 0 and not (
                club_service.get_club_score_by_unique_id(
                    db=db, unique_id=str(referral.id), campaign_key=FRIEND_KEY
                )
            )
            friend = db.query(User).filter(User.id == referral.friend_id).one()

            # a purchase proves the friend joined, so the channel is asked only without one
            bought = _has_qualifying_order(db, referral.friend_id)
            joined = bought or (
                (
                    (inviter_owed and level.pay_on == "join")
                    or (friend_owed and settings.friend_pay_on == "join")
                )
                and is_joined(friend)
            )

            if friend_owed and (
                bought or (settings.friend_pay_on == "join" and joined)
            ):
                inviter = db.query(User).filter(User.id == referral.inviter_id).one()
                _credit(
                    db,
                    referral,
                    referral.friend_id,
                    FRIEND_KEY,
                    settings.friend_bonus,
                    messages.REFERRAL_FRIEND_BONUS_DESCRIPTION.format(
                        full_name=html.escape(inviter.plain_name)
                    ),
                )
                friend_owed = False

            # a capped inviter stays owed and is paid on a later run, next month
            capped = settings.monthly_cap > 0 and (
                _rewarded_this_month(db, referral.inviter_id, now)
                >= settings.monthly_cap
            )
            if (
                inviter_owed
                and not capped
                and (bought or (level.pay_on == "join" and joined))
            ):
                _credit(
                    db,
                    referral,
                    referral.inviter_id,
                    INVITER_KEY,
                    level.points,
                    messages.REFERRAL_INVITER_REWARD_DESCRIPTION.format(
                        full_name=html.escape(friend.plain_name)
                    ),
                )
                referral.rewarded_at = now
                inviter_owed = False
                paid += 1

            if not inviter_owed and not friend_owed:
                referral.status = ReferralStatus.rewarded.value
            db.commit()
        except Exception as error:
            logger.error(f"Referral {referral.id} payout failed: {error}")
            db.rollback()
    return paid
