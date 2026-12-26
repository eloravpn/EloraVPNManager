import math
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    Integer,
    String,
    Boolean,
    BigInteger,
    ForeignKey,
    Table,
)

from sqlalchemy import Index, text
from sqlalchemy.orm import relationship

from src.commerce.schemas import (
    PaymentMethod,
    TransactionType,
    PaymentStatus,
    OrderStatus,
)
from src.database import Base


class Transaction(Base):
    __tablename__ = "transaction"
    __table_args__ = (
        Index(
            "ux_transaction_payment_type",
            "payment_id",
            "type",
            unique=True,
            sqlite_where=text("payment_id IS NOT NULL"),
            postgresql_where=text("payment_id IS NOT NULL"),
        ),
    )
    id = Column(Integer, primary_key=True, index=True)

    # Relations

    user_id = Column(Integer, ForeignKey("user.id"), index=True)
    user = relationship("User", back_populates="transactions")

    payment_id = Column(Integer, ForeignKey("payment.id"), nullable=True)
    payment = relationship("Payment", back_populates="transactions")

    payment_account_id = Column(
        Integer, ForeignKey("payment_account.id"), nullable=True
    )
    payment_account = relationship("PaymentAccount", back_populates="transactions")

    order_id = Column(Integer, ForeignKey("order.id"), nullable=True, index=True)
    order = relationship("Order", back_populates="transactions")

    description = Column(String(4000), nullable=True)

    amount = Column(BigInteger, default=0)

    # Who booked a row by hand, and why; the correction rows point at what they undo.
    created_by = Column(String(128), nullable=True)
    reason = Column(String(300), nullable=True)
    reverses_transaction_id = Column(
        Integer, ForeignKey("transaction.id"), nullable=True, unique=True
    )
    request_id = Column(String(64), nullable=True, unique=True)

    type = Column(
        Enum(TransactionType), nullable=False, default=TransactionType.payment
    )

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Payment(Base):
    __tablename__ = "payment"
    __table_args__ = (
        Index(
            "ux_payment_one_open_bot_topup",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'pending' AND source = 'BOT_TOPUP'"),
            postgresql_where=text("status = 'pending' AND source = 'BOT_TOPUP'"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    # Relations

    user_id = Column(Integer, ForeignKey("user.id"), index=True)
    user = relationship("User", back_populates="payments")

    order_id = Column(Integer, ForeignKey("order.id"), nullable=True, index=True)
    order = relationship("Order", back_populates="payments")

    payment_account_id = Column(
        Integer, ForeignKey("payment_account.id"), nullable=True
    )
    payment_account = relationship("PaymentAccount", back_populates="payments")

    transactions = relationship("Transaction", back_populates="payment")

    method = Column(
        Enum(PaymentMethod), nullable=False, default=PaymentMethod.money_order
    )

    total = Column(BigInteger, default=0)

    status = Column(Enum(PaymentStatus), nullable=False, default=PaymentStatus.pending)
    verify = Column(Boolean, default=True, nullable=False)
    # empty while nobody confirmed it: bot top-ups start with verify on by default
    verified_by = Column(String(128), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    source = Column(String(16), nullable=False, default="ADMIN", server_default="ADMIN")
    submitted_amount = Column(BigInteger, nullable=True)
    receipt_file_id = Column(String(255), nullable=True)
    receipt_fingerprint = Column(String(64), nullable=True, index=True)
    bonus_amount = Column(BigInteger, nullable=False, default=0, server_default="0")
    bonus_threshold_applied = Column(BigInteger, nullable=True)
    bonus_percent_applied = Column(Integer, nullable=True)
    reviewed_by_admin_id = Column(BigInteger, nullable=True)
    # the username; the line above is a Telegram ID, and only from the bot
    reviewed_by = Column(String(128), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    reject_reason = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def reversed(self) -> bool:
        """Approved first, canceled later. A rejected payment never had a transaction."""
        return self.status == PaymentStatus.canceled and bool(self.transactions)

    def set_verify(self, verify: bool, admin: Optional[str] = None) -> None:
        """Verifying again keeps the first name and time."""
        self.verify = bool(verify)
        if not self.verify:
            self.verified_by = self.verified_at = None
        elif admin and not self.verified_by:
            self.verified_by, self.verified_at = admin, datetime.utcnow()


class Order(Base):
    __tablename__ = "order"
    # One reserve (paid order) per account; orders without an account are free.
    __table_args__ = (
        Index(
            "uq_order_account_paid",
            "account_id",
            unique=True,
            postgresql_where=text("status = 'paid' AND account_id IS NOT NULL"),
            sqlite_where=text("status = 'paid' AND account_id IS NOT NULL"),
        ),
    )
    id = Column(Integer, primary_key=True, index=True)

    # Relations

    user_id = Column(Integer, ForeignKey("user.id"), index=True)
    user = relationship("User", back_populates="orders")

    host_zone_id = Column(
        Integer, ForeignKey("host_zone.id"), nullable=False, server_default=str(1)
    )
    host_zone = relationship("HostZone", back_populates="orders")

    account_id = Column(Integer, ForeignKey("account.id"), nullable=True)
    account = relationship("Account", back_populates="orders")

    service_id = Column(Integer, ForeignKey("service.id"), nullable=True)
    service = relationship("Service", back_populates="orders")

    payments = relationship("Payment", back_populates="order")

    transactions = relationship("Transaction", back_populates="order")

    status = Column(Enum(OrderStatus), nullable=False, default=OrderStatus.open)

    ip_limit = Column(Integer, default=0)
    duration = Column(Integer, default=1)
    data_limit = Column(BigInteger, nullable=True)

    total = Column(BigInteger, default=0)
    total_discount_amount = Column(BigInteger, default=0)
    # given back after delivery; the price above stays as it was sold
    refunded_amount = Column(BigInteger, nullable=False, default=0, server_default="0")

    # set by the order job while it delivers, so a cancel cannot refund meanwhile
    delivery_started_at = Column(DateTime, nullable=True)
    canceled_by = Column(String(128), nullable=True)
    cancel_reason = Column(String(300), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


service_host_zone = Table(
    "service_host_zone",
    Base.metadata,
    Column("service_id", ForeignKey("service.id"), primary_key=True),
    Column("host_zone_id", ForeignKey("host_zone.id"), primary_key=True),
)


class Service(Base):
    __tablename__ = "service"

    # Relations

    orders = relationship("Order", back_populates="service")

    host_zones = relationship(
        "HostZone", secondary=service_host_zone, back_populates="services"
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=True)

    duration = Column(Integer, default=1)
    data_limit = Column(BigInteger, nullable=True)
    ip_limit = Column(Integer, default=0)
    price = Column(BigInteger, default=0)
    discount = Column(Integer, default=0)
    enable = Column(Boolean, default=True, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def price_readable(self):
        if self.price and self.discount:
            return f"<del>{self.price :,}</del> {self.price - self.discount :,}"
        elif self.price:
            return f"{self.price :,}"
        else:
            return 0

    @property
    def price_readable_plain(self):
        if self.price and self.discount:
            return f"{self.price - self.discount :,}"
        elif self.price:
            return f"{self.price :,}"
        else:
            return 0

    @property
    def discount_percent(self):
        if self.price and self.discount:
            percent = math.ceil((self.discount / self.price) * 100)
            return percent
        else:
            return 0


class PaymentAccount(Base):
    __tablename__ = "payment_account"
    id = Column(Integer, primary_key=True, index=True)

    # Relations
    user_id = Column(Integer, ForeignKey("user.id"))
    user = relationship("User", back_populates="payment_accounts")

    # Account info
    card_number = Column(String(16), unique=True, index=True)
    account_number = Column(String(128), unique=True, index=True)
    bank_name = Column(String(128), unique=True, index=True)
    shaba = Column(String(128), unique=True, index=True)
    owner_name = Column(String(128))
    payment_notice = Column(String(300))
    owner_family = Column(String(128))

    # Settings
    enable = Column(Boolean, default=True)
    min_payment_for_bot = Column(BigInteger, default=0)
    min_payment_amount = Column(BigInteger, default=0)
    max_daily_transactions = Column(Integer, default=100)
    max_daily_amount = Column(BigInteger, default=1000000000)  # 1B default limit
    bonus_threshold = Column(BigInteger, nullable=True)
    bonus_percent = Column(Integer, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    payments = relationship("Payment", back_populates="payment_account")
    transactions = relationship("Transaction", back_populates="payment_account")
