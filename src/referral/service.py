from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.referral.models import Referral
from src.referral.schemas import ReferralStatus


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
