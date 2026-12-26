from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    Integer,
    String,
    Boolean,
    ForeignKey,
)
from sqlalchemy.orm import relationship

from src.database import Base
from src.hosts.schemas import HostType
from src.commerce.models import service_host_zone


class Host(Base):
    __tablename__ = "host"

    id = Column(Integer, primary_key=True, index=True)
    inbounds = relationship(
        "Inbound", back_populates="host", cascade="all, delete-orphan"
    )
    host_zone_id = Column(Integer, ForeignKey("host_zone.id"), nullable=False)
    host_zone = relationship("HostZone", back_populates="hosts")

    name = Column(String(128), index=True)
    domain = Column(String(128), unique=True, index=True)
    username = Column(String(34))
    password = Column(String(128))
    ip = Column(String(128), unique=True, index=True)
    link_address = Column(String(128))  # for customer links, before the domain
    port = Column(Integer, index=True)
    api_path = Column(String(400))
    enable = Column(Boolean, default=True)
    master = Column(Boolean, default=False)

    type = Column(Enum(HostType), nullable=False, default=HostType.x_ui_sanaei)

    last_contact_at = Column(DateTime)
    last_error = Column(String(255))

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def has_password(self) -> bool:
        return bool(self.password)

    @property
    def inbounds_on(self) -> int:
        """By their own switch: these go off and come back with the host."""
        return sum(bool(inbound.enable) for inbound in self.inbounds)

    @property
    def accounts_off(self) -> Optional[str]:
        # that module imports the hosts
        from src.inbounds.schemas import ACCOUNTS_OFF_PENDING

        states = {inbound.accounts_off for inbound in self.inbounds}
        if ACCOUNTS_OFF_PENDING in states:
            return ACCOUNTS_OFF_PENDING
        # off since before Elora turned accounts off on the server
        return "unknown" if None in states and not self.enable else None


class HostZone(Base):
    __tablename__ = "host_zone"

    hosts = relationship(
        "Host", back_populates="host_zone", cascade="all, delete-orphan"
    )
    accounts = relationship("Account", back_populates="host_zone")
    services = relationship(
        "Service", secondary=service_host_zone, back_populates="host_zones"
    )
    orders = relationship("Order", back_populates="host_zone")

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), index=True)
    description = Column(String(4000), index=True)
    max_account = Column(Integer, index=True, default=0)
    enable = Column(Boolean, default=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
