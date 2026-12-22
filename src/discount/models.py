from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
)

from src.database import Base
from src.discount.schemas import DiscountType, OfferKind


class DiscountOffer(Base):
    __tablename__ = "discount_offer"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    kind = Column(Enum(OfferKind), nullable=False)
    discount_type = Column(Enum(DiscountType), nullable=False)
    discount_value = Column(BigInteger, nullable=False)
    max_discount = Column(BigInteger, nullable=True)

    starts_at = Column(DateTime, nullable=True)
    ends_at = Column(DateTime, nullable=True)
    all_services = Column(Boolean, nullable=False, default=True)

    min_order_amount = Column(BigInteger, nullable=True)
    max_order_amount = Column(BigInteger, nullable=True)
    min_total_spent = Column(BigInteger, nullable=True)
    max_total_spent = Column(BigInteger, nullable=True)
    min_purchases = Column(Integer, nullable=True)
    max_purchases = Column(Integer, nullable=True)
    min_balance = Column(BigInteger, nullable=True)
    max_balance = Column(BigInteger, nullable=True)
    min_member_days = Column(Integer, nullable=True)
    max_member_days = Column(Integer, nullable=True)
    channel = Column(String(64), nullable=True)
    stacks_with_service_discount = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    max_uses = Column(Integer, nullable=True)
    max_uses_per_user = Column(Integer, nullable=False, default=1, server_default="1")
    valid_days = Column(Integer, nullable=True)
    used_count = Column(Integer, nullable=False, default=0, server_default="0")
    active = Column(Boolean, nullable=False, default=True, server_default="true")

    created_by = Column(String(128), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DiscountOfferService(Base):
    __tablename__ = "discount_offer_service"

    offer_id = Column(
        Integer, ForeignKey("discount_offer.id", ondelete="CASCADE"), primary_key=True
    )
    service_id = Column(
        Integer,
        ForeignKey("service.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )


class DiscountCode(Base):
    __tablename__ = "discount_code"

    id = Column(Integer, primary_key=True, index=True)
    offer_id = Column(
        Integer,
        ForeignKey("discount_offer.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code = Column(String(32), nullable=False, unique=True)
    user_id = Column(
        Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True
    )
    campaign_id = Column(
        Integer,
        ForeignKey("campaign.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class DiscountUse(Base):
    __tablename__ = "discount_use"

    id = Column(Integer, primary_key=True, index=True)
    # no ondelete on offer and code: a used offer cannot be deleted
    offer_id = Column(
        Integer, ForeignKey("discount_offer.id"), nullable=False, index=True
    )
    code_id = Column(
        Integer, ForeignKey("discount_code.id"), nullable=False, index=True
    )
    user_id = Column(
        Integer, ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True
    )
    order_id = Column(
        Integer, ForeignKey("order.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    gross = Column(BigInteger, nullable=False)
    service_discount = Column(BigInteger, nullable=False)
    code_discount = Column(BigInteger, nullable=False)
    paid = Column(BigInteger, nullable=False)
    first_purchase = Column(Boolean, nullable=False)
    # the order was canceled: the code works again and this use counts nowhere
    returned_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class DiscountSavedCode(Base):
    __tablename__ = "discount_saved_code"

    user_id = Column(
        Integer, ForeignKey("user.id", ondelete="CASCADE"), primary_key=True
    )
    code_id = Column(
        Integer,
        ForeignKey("discount_code.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = Column(DateTime, default=datetime.utcnow)
