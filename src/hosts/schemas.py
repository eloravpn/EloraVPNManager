import ipaddress
import re
from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, root_validator, validator

from src.inbounds.writer import UNSAFE_TEXT


class HostType(str, Enum):
    # default = "X-UI-MHSANAEI"
    x_ui_sanaei = "X-UI-MHSANAEI"
    x_ui_kafka = "X-UI-FRANZKAFKAYU"


class HostZoneBase(BaseModel):
    name: str
    description: str
    max_account: int
    enable: bool


class HostZoneCreate(HostZoneBase):
    pass


class HostZoneModify(HostZoneBase):
    id: int


class HostZoneResponse(HostZoneBase):
    id: int
    created_at: datetime
    modified_at: datetime

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class HostZonesResponse(BaseModel):
    host_zones: List[HostZoneResponse]
    total: int


def safe_text(cls, value):
    if isinstance(value, str) and UNSAFE_TEXT.search(value):
        raise ValueError("Control characters are not allowed")

    return value


HOST_NAME = re.compile(r"[\w-]+(\.[\w-]+)*\.?")


def clean_address(value):
    """A host name or an IP address, stripped; IPv6 in brackets. Blank stays blank."""
    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value:
        return value

    bracketed = value.startswith("[") and value.endswith("]")
    plain = value[1:-1] if bracketed else value
    try:
        # a scope id after % may be any text
        version = None if "%" in plain else ipaddress.ip_address(plain).version
    except ValueError:
        version = None

    if version == 6:
        value = f"[{plain}]"
    elif bracketed or (
        version is None
        # digits last is a mistyped IPv4 address
        and (
            not HOST_NAME.fullmatch(value)
            or value.rstrip(".").rsplit(".", 1)[-1].isdigit()
        )
    ):
        raise ValueError("Enter a host name or an IP address, without scheme or port")

    if len(value) > 128:
        raise ValueError("The address is too long")

    return value


def slashed_path(value: str) -> str:
    """/a/b, or empty."""
    value = value.strip().strip("/")
    return f"/{value}" if value else ""


def clean_path(value):
    if not isinstance(value, str):
        return value
    value = slashed_path(value)
    if len(value) > 400:
        raise ValueError("The path is too long")

    return value


class Host(BaseModel):
    host_zone_id: int
    name: str
    domain: str
    port: int
    username: str
    ip: Optional[str] = None
    link_address: Optional[str] = None
    api_path: str
    enable: bool
    master: bool
    type: HostType = HostType.x_ui_sanaei


class HostConnection(BaseModel):
    """What the x-ui client needs to sign in. Internal: never an API response."""

    id: Optional[int]
    name: str = ""
    domain: str = ""
    ip: str = ""
    port: int
    username: str = ""
    password: str = Field("", repr=False)
    api_path: str = ""
    master: bool = False
    type: HostType = HostType.x_ui_sanaei

    @validator("name", "domain", "ip", "username", "password", "api_path", pre=True)
    def empty_text(cls, value):
        return "" if value is None else value

    @property
    def address(self) -> str:
        return self.domain or self.ip

    class Config:
        orm_mode = True


class HostCheckRequest(HostConnection):
    password: Optional[str] = Field(None, repr=False)
    port: int = Field(..., ge=1, le=65535)

    _texts = validator("name", "username", allow_reuse=True)(safe_text)
    _domain = validator("domain", allow_reuse=True)(clean_address)
    _api_path = validator("api_path", allow_reuse=True)(clean_path)


class HostResponse(Host):
    id: int
    # old rows may hold null
    name: Optional[str]
    domain: Optional[str]
    port: Optional[int]
    username: Optional[str]
    api_path: Optional[str]
    enable: Optional[bool]
    master: Optional[bool]
    has_password: bool
    host_zone: HostZoneResponse
    last_contact_at: Optional[datetime]
    last_error: Optional[str]
    inbounds_on: int
    accounts_off: Optional[str]  # pending, unknown
    created_at: datetime
    modified_at: datetime

    @validator("ip")
    def hide_an_ip_that_is_the_domain(cls, ip, values):
        return None if ip == values.get("domain") else ip

    def dict(cls, *args, **kwargs):
        return super().dict(*args, **kwargs)

    class Config:
        orm_mode = True


class HostWrite(Host):
    """The rules for saving; a response must also read old rows."""

    name: str = Field(..., max_length=128)
    port: int = Field(..., ge=1, le=65535)
    username: str = Field(..., max_length=34)
    ip: Optional[str] = Field(None, max_length=128)

    # the password is a field of the classes below
    _texts = validator(
        "name",
        "username",
        "ip",
        "api_path",
        "password",
        allow_reuse=True,
        check_fields=False,
    )(safe_text)
    _domain = validator("domain", "link_address", allow_reuse=True)(clean_address)
    _api_path = validator("api_path", allow_reuse=True)(clean_path)

    @validator("name")
    def validate_name(cls, name: str):
        if not name:
            raise ValueError("Name can not be null")

        return name

    @validator("domain")
    def require_domain(cls, domain: str):
        if not domain:
            raise ValueError("Domain can not be blank")

        return domain

    @validator("ip")
    def strip_ip(cls, ip):
        return (ip or "").strip() or None

    @validator("link_address")
    def blank_link_address(cls, link_address):
        return link_address or None


# these two are here because the schemas of the inbounds import this module
class InboundFlow(str, Enum):
    xtls_rprx_vision = "xtls-rprx-vision"
    xtls_rprx_vision_udp443 = "xtls-rprx-vision-udp443"


class SafeTexts(BaseModel):
    _texts = validator("*", allow_reuse=True)(safe_text)


MAX_INBOUNDS = 500  # of one host, in a check and in a request


class PickedInbound(SafeTexts):
    """What the admin chooses for an x-ui inbound; x-ui itself is asked for the rest."""

    key: int = Field(..., ge=0, le=2147483647)
    remark: str = Field(..., max_length=128)
    flow: Optional[InboundFlow] = None
    copy_of: Optional[int] = Field(None, ge=1, le=2147483647)

    @validator("remark")
    def validate_remark(cls, remark: str):
        if not remark.strip():
            raise ValueError("Remark can not be blank")

        return remark


def each_key_once(cls, inbounds):
    if len({one.key for one in inbounds or ()}) < len(inbounds or ()):
        raise ValueError("The same x-ui inbound is there twice")

    return inbounds


class HostCreate(HostWrite):
    password: str = Field(..., max_length=128, repr=False)
    inbounds: List[PickedInbound] = Field([], max_items=MAX_INBOUNDS)

    _inbounds = validator("inbounds", allow_reuse=True)(each_key_once)


class HostModify(HostWrite):
    """`inbounds` names the new and edited ones; the others stay as they are."""

    id: int
    password: Optional[str] = Field(None, max_length=128, repr=False)
    inbounds: Optional[List[PickedInbound]] = Field(None, max_items=MAX_INBOUNDS)
    removed_inbounds: List[int] = []
    elora_only: bool = False  # leaves the accounts of the removed ones on the server

    _inbounds = validator("inbounds", allow_reuse=True)(each_key_once)


class HostsResponse(BaseModel):
    hosts: List[HostResponse]
    total: int
