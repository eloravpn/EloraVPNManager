from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    String,
    Boolean,
    ForeignKey,
    BigInteger,
    case,
    false,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import relationship, validates

from src import config
from src.database import Base


class Account(Base):
    __tablename__ = "account"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("user.id"), index=True)
    host_zone_id = Column(Integer, ForeignKey("host_zone.id"), nullable=False)
    host_zone = relationship("HostZone", back_populates="accounts")

    user = relationship("User", back_populates="accounts")
    notification = relationship(
        "Notification", back_populates="account", cascade="all, delete-orphan"
    )
    orders = relationship("Order", back_populates="account")
    service_title = Column(String(128), nullable=True)
    user_title = Column(String(128), nullable=True)
    uuid = Column(String(128), index=True, unique=True, nullable=False)
    email = Column(String(128), index=True, unique=True, nullable=False)
    enable = Column(Boolean, default=True)
    # set when a ban turned the service off, so lifting the ban turns on only these
    disabled_by_ban = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    ip_limit = Column(Integer, default=0)
    used_traffic = Column(BigInteger, default=0)
    data_limit = Column(BigInteger, nullable=True)

    started_at = Column(DateTime, nullable=True)
    expired_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow)

    @property
    def subscription_url(self):
        return config.SUBSCRIPTION_BASE_URL + "/" + self.uuid

    @property
    def is_test(self):
        if self.email.startswith(config.TEST_ACCOUNT_EMAIL_PREFIX):
            return True
        else:
            return False

    @hybrid_property
    def used_traffic_percent(self):
        # the column allows NULL; one such row would break the customer's whole bot menu
        if (self.data_limit or 0) > 0:
            return 100 * ((self.used_traffic or 0) / self.data_limit)
        else:
            return 0

    @hybrid_property
    def full_name(self):
        if self.user:
            return self.user.full_name
        else:
            return None

    @used_traffic_percent.expression
    def used_traffic_percent(cls):
        return case(
            (cls.data_limit > 0, 100 * (cls.used_traffic / cls.data_limit)),
            else_=0,
        )

    @validates("uuid")
    def validate_uuid(self, key, uuid):
        UUID(uuid, version=4)
        return uuid


class AccountUsedTraffic(Base):
    """Usage log behind the traffic charts. It outlives resets, renewals and the
    account itself, so account_id and host_zone_id are plain numbers, not FKs."""

    __tablename__ = "account_used_traffic"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, index=True)
    # the account's zone when the traffic was recorded; a renewal may move it
    host_zone_id = Column(Integer, nullable=True)
    download = Column(BigInteger, default=0)
    upload = Column(BigInteger, default=0)

    created_at = Column(DateTime, default=datetime.utcnow, index=True)
