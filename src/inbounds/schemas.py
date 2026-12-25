from datetime import datetime
from enum import Enum
from typing import Any, List, Optional

from pydantic import BaseModel, validator
from pydantic.utils import GetterDict

from src.hosts.schemas import HostResponse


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


class InboundCreate(BaseModel):
    remark: str
    host_id: int
    key: int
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


class InboundLinkCreate(BaseModel):
    remark: str
    inbound_id: int
    port: int
    domain: str
    host: str
    sni: str
    address: str
    path: str
    pbk: Optional[str]
    sid: Optional[str]
    spx: Optional[str]
    alpns: Optional[List[str]] = None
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


class InboundLinkModify(InboundLinkCreate):
    id: int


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
    created_at: Optional[datetime]
    modified_at: Optional[datetime]

    class Config:
        orm_mode = True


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
    missing_since: Optional[datetime]
    other_protocol: Optional[str]
    links: List[InboundLinkResponse]
    created_at: datetime
    modified_at: datetime

    class Config:
        orm_mode = True
        getter_dict = SavedSettingsGetter


class InboundsResponse(BaseModel):
    inbounds: List[InboundResponse]
    total: int
