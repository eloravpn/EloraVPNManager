import json
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    JSON,
    String,
    Boolean,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from src.database import Base
from src.inbounds.schemas import (
    InboundSecurity,
    InboundType,
    InboundFingerPrint,
    InboundFlow,
    InboundNetwork,
)
from src.inbounds.writer import defaults, uses_path

PREVIEW_UUID = "00000000-0000-4000-8000-000000000000"


class Inbound(Base):
    __tablename__ = "inbound"
    __table_args__ = (UniqueConstraint("host_id", "key"),)

    id = Column(Integer, primary_key=True, index=True)
    host_id = Column(Integer, ForeignKey("host.id"))
    inbound_configs = relationship(
        "InboundConfig", back_populates="inbound", cascade="all, delete-orphan"
    )
    links = relationship(
        "InboundLink",
        back_populates="inbound",
        cascade="all, delete-orphan",
        order_by="[InboundLink.remark, InboundLink.id]",
    )
    host = relationship("Host", back_populates="inbounds")
    key = Column(Integer, index=True, nullable=False)
    remark = Column(String(128), index=True)
    port = Column(Integer, index=True)
    domain = Column(String(128), index=True)
    request_host = Column(String(128), index=True)
    sni = Column(String(128), index=True)
    address = Column(String(128), index=True)
    path = Column(String(400))
    enable = Column(Boolean, default=True)
    develop = Column(Boolean, default=False)

    security = Column(
        Enum(InboundSecurity),
        unique=False,
        nullable=False,
        default=InboundSecurity.default.value,
    )

    flow = Column(
        Enum(InboundFlow, native_enum=False, validate_strings=False),
        unique=False,
        nullable=True,
    )

    type = Column(Enum(InboundType), nullable=False, default=InboundType.default.value)

    settings = Column(JSON(none_as_null=True))  # as read from x-ui
    missing_since = Column(DateTime)
    other_protocol = Column(String(64))
    accounts_off = Column(String(16))  # ACCOUNTS_OFF_* in schemas.py
    flow_pending = Column(Boolean)

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def protocol(self) -> str:
        return self.settings["protocol"] if self.settings else self.type.value

    @property
    def paused(self) -> bool:
        return bool(self.missing_since or self.other_protocol)

    @property
    def x_ui_state(self) -> str:
        if self.missing_since:
            return "missing"
        if self.other_protocol:
            return "other_type"
        if not self.settings:
            return "not_read"
        return "ok" if self.settings["enable"] else "off"

    @property
    def off_in_x_ui(self) -> bool:
        """As in the last copy, also when the inbound is missing now."""
        return bool(self.settings) and not self.settings["enable"]

    @property
    def link_defaults(self) -> Optional[Dict[str, Any]]:
        """What a blank field of a link means now."""
        if not self.settings:
            return None
        # that module imports this one
        from src.inbounds.links import host_address

        values = defaults(self.settings, host_address(self.host))._asdict()
        return {
            **values,
            "finger_print": values["fingerprint"],
            "remark": self.remark,
            "internal_only": self.settings["internal_only"],
            "uses_path": uses_path(
                self.settings.get("network"), self.settings.get("transport") or {}
            ),
        }


class InboundLink(Base):
    __tablename__ = "inbound_link"

    id = Column(Integer, primary_key=True)
    inbound_id = Column(
        Integer,
        ForeignKey("inbound.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    inbound = relationship("Inbound", back_populates="links")
    remark = Column(String(128))
    port = Column(Integer)
    domain = Column(String(128))
    host = Column(String(128))
    sni = Column(String(128))
    address = Column(String(128))
    path = Column(String(400))
    pbk = Column(String(400))
    sid = Column(String(400))
    spx = Column(String(400))
    alpn = Column(String(400))
    enable = Column(Boolean, default=True)
    develop = Column(Boolean, default=False)

    # values of the enums in schemas.py, never their members
    finger_print = Column(String(32))
    security = Column(String(32))
    network = Column(String(32))
    type = Column(String(32))

    pinned = Column(Boolean, nullable=False, default=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def alpns(self):
        """Deserialize JSON string into a Python list."""
        if self.alpn:
            try:
                return json.loads(self.alpn)
            except json.JSONDecodeError as e:
                raise ValueError(
                    f"Invalid JSON stored in alpn: {self.alpn}. Error: {str(e)}"
                )
        return None

    @alpns.setter
    def alpns(self, value):
        """Serialize a Python list into a JSON string for alpn."""
        if value is not None:
            # Ensure the list is in a correct format
            if isinstance(value, str):
                # If the value is a string like "{h2,h3}", convert it into a list
                value = [item.strip() for item in value.strip("{}").split(",")]

            try:
                self.alpn = json.dumps(value)  # Store as a valid JSON string
            except (TypeError, ValueError) as e:
                raise ValueError(f"Invalid value for alpns: {value}. Error: {str(e)}")
        else:
            self.alpn = None  # Set to None if no value is provided

    @property
    def preview(self) -> Optional[str]:
        """The link as a customer gets it, or None if it cannot be written."""
        # that module imports this one
        from src.inbounds.links import name_of, values_of, write_link

        try:
            return write_link(
                self, PREVIEW_UUID, values_of(self).address, name_of(self)
            )
        except Exception:  # one bad link must not break the list
            return None

    @property
    def problem(self) -> Optional[str]:
        from src.inbounds.links import problem_of

        return problem_of(self, PREVIEW_UUID)


class InboundConfig(Base):
    __tablename__ = "inbound_config"

    id = Column(Integer, primary_key=True, index=True)
    inbound_id = Column(Integer, ForeignKey("inbound.id"), nullable=True)
    inbound = relationship("Inbound", back_populates="inbound_configs")
    remark = Column(String(128), index=True)
    port = Column(Integer, index=True)
    domain = Column(String(128), index=True)
    host = Column(String(128), index=True)
    sni = Column(String(128), index=True)
    address = Column(String(128), index=True)
    path = Column(String(400))
    pbk = Column(String(400))
    sid = Column(String(400))
    spx = Column(String(400))
    enable = Column(Boolean, default=True)
    develop = Column(Boolean, default=False)

    finger_print = Column(
        Enum(InboundFingerPrint),
        unique=False,
        nullable=False,
        default=InboundFingerPrint.default.value,
    )

    security = Column(
        Enum(InboundSecurity),
        unique=False,
        nullable=False,
        default=InboundSecurity.default.value,
    )

    network = Column(
        Enum(InboundNetwork),
        unique=False,
        nullable=False,
        default=InboundNetwork.ws.value,
    )

    alpn = Column(String(400))

    type = Column(Enum(InboundType), nullable=False, default=InboundType.default.value)

    created_at = Column(DateTime, default=datetime.utcnow)
    modified_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
