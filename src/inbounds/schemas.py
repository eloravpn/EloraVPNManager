from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, validator
from pydantic.utils import GetterDict

from src.hosts.schemas import HostResponse
from src.inbounds.writer import FINGERPRINTS, NETWORKS, SECURITIES, UNSAFE_TEXT

# Inbound.accounts_off: turning off the accounts in x-ui
ACCOUNTS_OFF_PENDING = "pending"
ACCOUNTS_OFF_DONE = "done"


class InboundType(str, Enum):
    default = "vless"

    VMess = "vmess"
    VLESS = "vless"
    Trojan = "trojan"
    Shadowsocks = "shadowsocks"


class InboundSecurity(str, Enum):
    default = "tls"

    none = "none"
    tls = "tls"
    reality = "reality"


class InboundNetwork(str, Enum):
    ws = "ws"
    tcp = "tcp"
    grpc = "grpc"
    kcp = "kcp"
    http = "http"
    httpupgrade = "httpupgrade"
    splithttp = "splithttp"


class ALPN(str, Enum):
    h2 = "h2"
    h3 = "h3"
    http1 = "http/1.1"


class InboundFingerPrint(str, Enum):
    default = "none"

    none = "none"
    chrome = "chrome"
    firefox = "firefox"


class InboundFlow(str, Enum):
    xtls_rprx_vision = "xtls-rprx-vision"
    xtls_rprx_vision_udp443 = "xtls-rprx-vision-udp443"


class SafeTexts(BaseModel):
    @validator("*")
    def refuse_unsafe_text(cls, value):
        if isinstance(value, str) and UNSAFE_TEXT.search(value):
            raise ValueError("Control characters are not allowed")

        return value


class InboundCreate(SafeTexts):
    remark: str = Field(..., max_length=128)
    host_id: int
    key: int = Field(..., ge=0, le=2147483647)
    type: InboundType = InboundType.default
    flow: Optional[InboundFlow] = None
    enable: bool = True

    @validator("remark")
    def validate_remark(cls, remark: str):
        if not remark.strip():
            raise ValueError("Remark can not be blank")

        return remark


class InboundModify(InboundCreate):
    id: int


class PinnedLink(SafeTexts):
    """The rules for a link that does not follow x-ui."""

    remark: str = Field(..., max_length=128)
    inbound_id: int
    port: int = Field(..., ge=0, le=65535)  # old rows may have 0
    domain: str = Field(..., max_length=128)
    host: str = Field(..., max_length=128)
    sni: str = Field(..., max_length=128)
    address: str = Field(..., max_length=128)
    path: str = Field(..., max_length=400)
    pbk: Optional[str] = Field(None, max_length=400)
    sid: Optional[str] = Field(None, max_length=400)
    spx: Optional[str] = Field(None, max_length=400)
    # saved as JSON in 400 characters: more of the longest value would not fit
    alpns: Optional[List[ALPN]] = Field(None, max_items=33)
    enable: bool
    develop: bool
    network: InboundNetwork = InboundNetwork.ws
    finger_print: InboundFingerPrint = InboundFingerPrint.default
    security: InboundSecurity = InboundSecurity.default
    type: InboundType = InboundType.default

    @validator("remark")
    def validate_remark(cls, remark: str):
        if not remark:
            raise ValueError("Remark can not be null")

        return remark

    class Config:
        # the columns are text; without validate_all a default stays a member
        use_enum_values = True
        validate_all = True


def one_of(names):
    def check(cls, value):
        if value is not None and value not in names:
            raise ValueError(f"Choose one of: {', '.join(names)}")

        return value

    return check


class InboundLinkCreate(SafeTexts):
    """A link that follows x-ui: a blank field means the value in x-ui."""

    inbound_id: int
    remark: Optional[str] = Field(None, max_length=128)
    address: Optional[str] = Field(None, max_length=128)
    port: Optional[int] = Field(None, ge=1, le=65535)
    security: Optional[str]
    network: Optional[str]
    sni: Optional[str] = Field(None, max_length=128)
    host: Optional[str] = Field(None, max_length=128)
    path: Optional[str] = Field(None, max_length=400)
    finger_print: Optional[str]
    alpns: Optional[List[ALPN]] = Field(None, max_items=33)
    pbk: Optional[str] = Field(None, max_length=400)
    sid: Optional[str] = Field(None, max_length=400)
    spx: Optional[str] = Field(None, max_length=400)
    domain: Optional[str] = Field(None, max_length=128)
    enable: bool = True
    develop: bool = False

    _security = validator("security", allow_reuse=True)(one_of(SECURITIES))
    _network = validator("network", allow_reuse=True)(one_of(NETWORKS))
    _finger_print = validator("finger_print", allow_reuse=True)(one_of(FINGERPRINTS))

    @validator("*", pre=True)
    def blank_is_empty(cls, value):
        if isinstance(value, str):
            value = value.strip()

        return None if value in ([], "") else value

    class Config:
        use_enum_values = True


class LinkDefaults(BaseModel):
    """Never add a value that customers must not see."""

    remark: Optional[str]
    address: Optional[str]
    port: Optional[int]
    security: Optional[str]
    network: Optional[str]
    sni: Optional[str]
    host: Optional[str]
    path: Optional[str]
    finger_print: Optional[str]
    alpns: Optional[List[str]]
    pbk: Optional[str]
    sid: Optional[str]
    internal_only: bool
    uses_path: bool


class ReadableAlpnGetter(GetterDict):
    """One old row with an unreadable ALPN must not break the whole list."""

    def get(self, key: Any, default: Any = None) -> Any:
        if key != "alpns":
            return super().get(key, default)
        try:
            alpns = self._obj.alpns
        except ValueError:
            return None
        readable = isinstance(alpns, list) and all(
            isinstance(alpn, str) and not UNSAFE_TEXT.search(alpn) for alpn in alpns
        )
        return alpns if readable else None


class InboundLinkResponse(BaseModel):
    id: int
    inbound_id: int
    remark: Optional[str]
    port: Optional[int]
    domain: Optional[str]
    host: Optional[str]
    sni: Optional[str]
    address: Optional[str]
    path: Optional[str]
    pbk: Optional[str]
    sid: Optional[str]
    spx: Optional[str]
    alpns: Optional[List[str]]
    enable: Optional[bool]
    develop: Optional[bool]
    network: Optional[str]
    finger_print: Optional[str]
    security: Optional[str]
    type: Optional[str]
    pinned: bool
    preview: Optional[str]
    problem: Optional[str]
    created_at: Optional[datetime]
    modified_at: Optional[datetime]

    class Config:
        orm_mode = True
        getter_dict = ReadableAlpnGetter


class SwitchPreview(BaseModel):
    id: int
    name: Optional[str]
    inbound: Optional[str]
    old: Optional[str]
    new: Optional[str]
    problem: Optional[str]
    kept: Dict[str, Any]


class SwitchPreviews(BaseModel):
    links: List[SwitchPreview]


# in one request; the rest is offered after it
MAX_SWITCHED = 500


class SwitchLink(BaseModel):
    id: int
    new: str = Field(..., max_length=200000)


class SwitchRequest(BaseModel):
    links: List[SwitchLink] = Field(..., min_items=1, max_items=MAX_SWITCHED)


class SavedSettingsGetter(GetterDict):
    """Reads these from the saved settings; the columns with such names are unused."""

    def get(self, key: Any, default: Any = None) -> Any:
        if key in ("port", "network", "security"):
            return (self._obj.settings or {}).get(key)
        return super().get(key, default)


class InboundResponse(BaseModel):
    id: int
    remark: Optional[str]
    host_id: int
    host: HostResponse
    key: int
    type: InboundType
    protocol: str
    flow: Optional[InboundFlow]
    enable: Optional[bool]
    port: Optional[int]
    network: Optional[str]
    security: Optional[str]
    x_ui_state: str
    off_in_x_ui: bool
    missing_since: Optional[datetime]
    other_protocol: Optional[str]
    accounts_off: Optional[str]
    link_defaults: Optional[LinkDefaults]
    links: List[InboundLinkResponse]
    created_at: datetime
    modified_at: datetime

    class Config:
        orm_mode = True
        getter_dict = SavedSettingsGetter


class InboundsResponse(BaseModel):
    inbounds: List[InboundResponse]
    total: int
