"""Reads an x-ui inbound, keeping only what a customer's link needs.

Values are picked by name, so a field that a later x-ui adds is dropped. Some
parts are passed on whole: mask settings, quicParams, xmux, downloadSettings and
the xhttp headers. There only the names in SERVER_ONLY are dropped, so an unknown
secret would stay. The rules follow 3x-ui v3.13.0, internal/sub/service.go.
"""

import ipaddress
import json
import re
from typing import Any, Dict, List, NamedTuple, Optional

from src.inbounds import writer

STREAM_PROTOCOLS = ("vmess", "vless", "trojan", "shadowsocks")
# x-ui writes these links with TLS whatever the security field says
TLS_ONLY_PROTOCOLS = ("hysteria", "masque")

# Server values an admin may have pasted into the parts that are kept as they are
SERVER_ONLY = {
    "privatekey",
    "private_key",
    "secretkey",
    "mldsa65seed",
    "decryption",
    "certificates",
    "certificate",
    "certificatefile",
    "keyfile",
    "echserverkeys",
}

FINALMASK_TYPES = {
    "tcp": ("header-custom", "fragment", "sudoku", "xmc"),
    "udp": (
        "salamander",
        "mkcp-legacy",
        "xdns",
        "xicmp",
        "noise",
        "header-custom",
        "realm",
        "udphop",
        "sudoku",
        "turn",
    ),
}

KCP_MASK_HEADERS = {
    "dns": "dns",
    "dtls": "dtls",
    "srtp": "srtp",
    "utp": "utp",
    "wechat": "wechat-video",
    "wireguard": "wireguard",
}

XHTTP_PADDING_FIELDS = (
    "xPaddingKey",
    "xPaddingHeader",
    "xPaddingPlacement",
    "xPaddingMethod",
)
XHTTP_TEXT_FIELDS = (
    "mode",
    "xPaddingBytes",
    "uplinkHTTPMethod",
    "sessionIDPlacement",
    "sessionIDKey",
    "sessionIDTable",
    "sessionIDLength",
    "seqPlacement",
    "seqKey",
    "uplinkDataPlacement",
    "uplinkDataKey",
    "scMaxEachPostBytes",
    "scMinPostsIntervalMs",
)
XHTTP_CORE_DEFAULTS = {"scMaxEachPostBytes": "1000000", "scMinPostsIntervalMs": "30"}
# Older clients read the old names, so x-ui shares both
XHTTP_OLD_NAMES = {
    "sessionPlacement": "sessionIDPlacement",
    "sessionKey": "sessionIDKey",
}

AWG_NUMBERS = ("mtu", "jc", "jmin", "jmax", "s1", "s2", "s3", "s4")
AWG_FLAGS = ("randomTrailers", "disableCookies")
AWG_TEXTS = (
    "publicKey",
    "primaryDns",
    "secondaryDns",
    "clientAllowedIPs",
    "h1",
    "h2",
    "h3",
    "h4",
    "i1",
    "i2",
    "i3",
    "i4",
    "i5",
    "headerProtectionKey",
    "contentPaddingAddition",
    "rekeyAfterTime",
    "rekeyTimeout",
    "rejectAfterTime",
    "keepaliveTimeout",
    "maxHandshakeAttempts",
)


class RemoteInbound(NamedTuple):
    key: int
    remark: str
    params: Dict[str, Any]


class UnreadableInbound(ValueError):
    """The message never quotes the reply, which holds server secrets."""


def read_inbound(
    obj: Dict[str, Any], option: Optional[Dict[str, Any]] = None
) -> RemoteInbound:
    """`option` is the inbound's row in x-ui's /inbounds/options."""
    obj, option = _dict(obj), _dict(option)
    key, port, protocol = obj.get("id"), obj.get("port"), _text(obj.get("protocol"))
    if type(key) is not int:
        raise UnreadableInbound("The inbound has no id")
    if not protocol:
        raise UnreadableInbound("The inbound has no protocol")
    if type(port) is not int or not 0 <= port <= 65535:
        raise UnreadableInbound("The inbound has no valid port")
    settings = _json_object(obj, "settings")
    stream = _json_object(obj, "streamSettings")

    network = _text(stream.get("network"))
    if network == "splithttp":
        network = "xhttp"
    security = _text(stream.get("security")) or "none"
    if protocol in TLS_ONLY_PROTOCOLS:
        security = "tls"
    listen = _text(obj.get("listen")).strip()

    try:
        groups = _groups(protocol, network, security, settings, stream, option)
    except RecursionError:
        raise UnreadableInbound("The inbound is nested too deeply") from None

    return RemoteInbound(
        key=key,
        remark=_text(obj.get("remark")),
        params={
            "protocol": protocol,
            "enable": obj.get("enable") is True,
            "internal_only": _is_internal(listen),
            "disable_flow": obj.get("disableFlow") is True,
            "address": _address(obj, option, listen),
            "port": port,
            "network": network or None,
            "security": security,
            **groups,
        },
    )


def is_available(params: Dict[str, Any]) -> bool:
    """Elora can add an inbound of this type."""
    method = (params.get("settings") or {}).get("method") or ""
    return params["protocol"] in writer.TYPES and not (
        params["protocol"] == "shadowsocks" and method.startswith("2022-")
    )


def default_flow(params: Dict[str, Any]) -> Optional[str]:
    """What a new inbound gets."""
    vision = (
        params["protocol"] == "vless"
        and params["network"] == "tcp"
        and params["security"] in ("tls", "reality")
        and not params["disable_flow"]
    )
    return "xtls-rprx-vision" if vision else None


def _groups(protocol, network, security, settings, stream, option):
    groups = {}
    if protocol in SETTINGS_READERS:
        groups["settings"] = SETTINGS_READERS[protocol](settings, stream, option)
    if protocol in STREAM_PROTOCOLS and network in TRANSPORT_READERS:
        groups["transport"] = TRANSPORT_READERS[network](stream)
    if protocol in STREAM_PROTOCOLS + ("masque", "wireguard"):
        groups["finalmask"] = _finalmask(stream)
    if protocol in STREAM_PROTOCOLS + TLS_ONLY_PROTOCOLS and security == "tls":
        groups["tls"] = _tls(stream)
    # x-ui makes no link for Shadowsocks with REALITY
    if protocol in ("vmess", "vless", "trojan") and security == "reality":
        groups["reality"] = _reality(stream)
    return _filled(groups)


# Typed access: a value of another type reads as empty


def _dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _texts(value: Any) -> List[str]:
    return [item for item in _list(value) if _text(item)]


def _first_text(value: Any) -> str:
    return _text(next(iter(_list(value)), ""))


def _positive(value: Any) -> Optional[int]:
    return value if type(value) is int and value > 0 else None


def _filled(values: Dict[str, Any]) -> Dict[str, Any]:
    """Without the empty values; 0 and False are real values and stay."""
    return {k: v for k, v in values.items() if v not in (None, "", [], {})}


def _json_object(obj: Dict[str, Any], field: str) -> Dict[str, Any]:
    value = obj.get(field)
    if isinstance(value, str):
        try:
            value = json.loads(value.strip() or "null")
        except (ValueError, RecursionError):
            value = False
    # Raised out here so that the error does not carry the JSON error, which
    # holds the whole text
    if value is not None and not isinstance(value, dict):
        raise UnreadableInbound(f"The inbound's {field} cannot be read")
    return value or {}


def _shared(value: Any) -> Any:
    """A copy of a value that x-ui shares as it is, without server values."""
    if isinstance(value, dict):
        return {k: _shared(v) for k, v in value.items() if k.lower() not in SERVER_ONLY}
    if isinstance(value, list):
        return [_shared(item) for item in value]
    return value


# Address


def _ip(host: str):
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _is_internal(listen: str) -> bool:
    ip = _ip(listen)
    return (
        listen.startswith(("@", "/"))
        or listen.lower() == "localhost"
        or (ip is not None and ip.is_loopback)
    )


def _address(obj: Dict[str, Any], option: Dict[str, Any], listen: str) -> Optional[str]:
    ip = _ip(listen)
    if _is_internal(listen) or (ip is not None and ip.is_unspecified):
        listen = ""
    node = _text(option.get("nodeAddress")).strip()
    strategy = obj.get("shareAddrStrategy")
    if strategy == "listen":
        candidates = [listen, node]
    elif strategy == "custom":
        candidates = [_text(obj.get("shareAddr")).strip(), node, listen]
    else:
        candidates = [node, listen]
    return next(filter(None, candidates), None)


# Own parameters of each type


def _vless(settings, stream, option):
    encryption = _text(settings.get("encryption"))
    return {} if encryption == "none" else _filled({"encryption": encryption})


def _shadowsocks(settings, stream, option):
    method = _text(settings.get("method"))
    password = settings.get("password") if method.startswith("2022") else None
    return _filled({"method": method, "password": _text(password)})


def _hysteria(settings, stream, option):
    values = {"version": _positive(settings.get("version")) or 2}
    masks = _masks(stream, "udp")
    for mask in masks:
        password = _text(_dict(mask.get("settings")).get("password"))
        if mask["type"] == "salamander" and password:
            size = _packet_size(_text(mask["settings"].get("packetSize")))
            values["obfs"] = "gecko" if size else "salamander"
            values["obfs_password"] = password
            values["packet_size"] = size
            break

    hops = [
        _text(_dict(mask.get("settings")).get("remotePorts")).strip()
        for mask in masks
        if mask["type"] == "udphop"
    ]
    quic = _dict(_dict(stream.get("finalmask")).get("quicParams"))
    hops.append(_text(_dict(quic.get("udpHop")).get("ports")).strip())
    values["hop_ports"] = next(filter(None, hops), "")
    return _filled(values)


def _packet_size(value: str) -> str:
    # Newer Python 3.9 releases refuse to turn very long digit texts into int
    match = re.fullmatch(r"0*([0-9]{1,4})-0*([0-9]{1,4})", value)
    if not match:
        return ""
    low, high = int(match[1]), int(match[2])
    return f"{low}-{high}" if 1 <= low <= high <= 2048 else ""


def _tuic(settings, stream, option):
    server = (
        _dict(option.get("tuicServer")) or _dict(settings.get("server")) or settings
    )
    return _filled(
        {
            "congestion_control": _text(server.get("congestion_control")) or "bbr",
            "udp_relay_mode": _text(server.get("udp_relay_mode")),
            "sni": _text(server.get("sni")),
            "alpn": _texts(server.get("alpn")),
        }
    )


def _masque(settings, stream, option):
    return _filled({"path": _text(_dict(stream.get("masqueSettings")).get("path"))})


def _wireguard(settings, stream, option):
    return _filled(
        {
            "public_key": _text(option.get("wgPublicKey")),
            "mtu": _positive(settings.get("mtu")),
            "dns": _text(settings.get("dns")),
        }
    )


def _amneziawg(settings, stream, option):
    server = _dict(option.get("awgServer")) or _dict(settings.get("server"))
    values = {name: _text(server.get(name)) for name in AWG_TEXTS}
    values.update({n: server.get(n) for n in AWG_NUMBERS if type(server.get(n)) is int})
    values.update({n: server.get(n) for n in AWG_FLAGS if type(server.get(n)) is bool})
    return _filled(values)


def _mtproto(settings, stream, option):
    domain = _text(settings.get("fakeTlsDomain")).strip()
    return {"domain": domain or "www.cloudflare.com"}


def _http(settings, stream, option):
    return _sign_in(settings, bool(_list(settings.get("accounts"))))


def _mixed(settings, stream, option):
    return _sign_in(settings, settings.get("auth") == "password")


def _sign_in(settings: Dict[str, Any], needed: bool) -> Dict[str, Any]:
    if needed:
        for account in map(_dict, _list(settings.get("accounts"))):
            user, password = _text(account.get("user")), _text(account.get("pass"))
            if user and password:
                return {"sign_in": True, "user": user, "password": password}
    return {"sign_in": needed}


SETTINGS_READERS = {
    "vless": _vless,
    "shadowsocks": _shadowsocks,
    "hysteria": _hysteria,
    "tuic": _tuic,
    "masque": _masque,
    "wireguard": _wireguard,
    "amneziawg": _amneziawg,
    "mtproto": _mtproto,
    "http": _http,
    "mixed": _mixed,
}


# Transport


def _header_host(headers: Any) -> str:
    for name, value in _dict(headers).items():
        if name.lower() == "host":
            return _first_text(value) or _text(value)
    return ""


def _path_and_host(settings: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "path": _text(settings.get("path")),
        "host": _text(settings.get("host")) or _header_host(settings.get("headers")),
    }


def _tcp(stream):
    header = _dict(_dict(stream.get("tcpSettings")).get("header"))
    if header.get("type") != "http":
        return {}
    request, response = _dict(header.get("request")), _dict(header.get("response"))
    return _filled(
        {
            "header_type": "http",
            "path": _first_text(request.get("path")),
            "host": _header_host(response.get("headers"))
            or _header_host(request.get("headers")),
        }
    )


def _ws(stream):
    return _filled(_path_and_host(_dict(stream.get("wsSettings"))))


def _httpupgrade(stream):
    return _filled(_path_and_host(_dict(stream.get("httpupgradeSettings"))))


def _grpc(stream):
    grpc = _dict(stream.get("grpcSettings"))
    return _filled(
        {
            "service_name": _text(grpc.get("serviceName")),
            "authority": _text(grpc.get("authority")),
            "multi_mode": grpc.get("multiMode") is True,
        }
    )


def _kcp(stream):
    kcp = _dict(stream.get("kcpSettings"))
    header_type = _text(_dict(kcp.get("header")).get("type"))
    seed = _text(kcp.get("seed"))
    # Newer x-ui keeps the header and the seed as masks
    for mask in _masks(stream, "udp"):
        if mask["type"] != "mkcp-legacy":
            continue
        legacy = _dict(mask.get("settings"))
        header = _text(legacy.get("header"))
        if header:
            header_type = KCP_MASK_HEADERS.get(header, header_type)
        else:
            seed = _text(legacy.get("value"))
    return _filled(
        {
            "header_type": "" if header_type == "none" else header_type,
            "seed": seed,
            "mtu": _positive(kcp.get("mtu")),
            "tti": _positive(kcp.get("tti")),
        }
    )


def _xhttp(stream):
    xhttp = _dict(stream.get("xhttpSettings")) or _dict(stream.get("splithttpSettings"))
    # Xray reads a nested `extra` instead of the fields around it, except these three
    if "extra" in xhttp and isinstance(xhttp["extra"], (dict, type(None))):
        outer = {k: xhttp.get(k) for k in ("path", "host", "mode")}
        xhttp = {**_dict(xhttp["extra"]), **outer}
    return _filled(
        {
            **_path_and_host(xhttp),
            "mode": _text(xhttp.get("mode")),
            "extra": _xhttp_extra(xhttp),
        }
    )


def _xhttp_extra(xhttp: Dict[str, Any]) -> Dict[str, Any]:
    extra = {
        name: _text(xhttp.get(name))
        for name in XHTTP_TEXT_FIELDS
        if xhttp.get(name) != XHTTP_CORE_DEFAULTS.get(name)
    }
    if xhttp.get("xPaddingObfsMode") is True:
        extra["xPaddingObfsMode"] = True
        extra.update({name: _text(xhttp.get(name)) for name in XHTTP_PADDING_FIELDS})
    for old, new in XHTTP_OLD_NAMES.items():
        extra[old] = extra[new] = extra.get(new) or _text(xhttp.get(old))
    chunk_size = xhttp.get("uplinkChunkSize")
    if type(chunk_size) in (str, int, float) and chunk_size:
        extra["uplinkChunkSize"] = chunk_size
    if xhttp.get("noGRPCHeader") is True:
        extra["noGRPCHeader"] = True
    for name in ("xmux", "downloadSettings"):
        extra[name] = _shared(_dict(xhttp.get(name)))
    extra = _clean_downloads(extra)
    headers = _shared(_dict(xhttp.get("headers")))
    extra["headers"] = {k: v for k, v in headers.items() if k.lower() != "host"}
    return _filled(extra)


MAX_DOWNLOADS = 4  # inside each other: every level copies all that is below it


# Not called from _shared: fastapi_responses follows the calls from an endpoint and
# never ends when two functions call each other, only when one calls itself.
def _clean_downloads(value: Any, depth: int = 0) -> Any:
    """Cleans the masks of each downloadSettings, which can hold another one."""
    if isinstance(value, list):
        return [_clean_downloads(item, depth) for item in value]
    if not isinstance(value, dict):
        return value
    cleaned = {}
    for name, item in value.items():
        inside = depth
        if name.lower() == "downloadsettings":
            inside += 1
            if inside > MAX_DOWNLOADS:
                raise UnreadableInbound("The inbound is nested too deeply")
            masks = _finalmask(_dict(item))
            item = {k: v for k, v in _dict(item).items() if k.lower() != "finalmask"}
            if masks:
                item["finalmask"] = masks
        cleaned[name] = _clean_downloads(item, inside)
    return cleaned


TRANSPORT_READERS = {
    "tcp": _tcp,
    "ws": _ws,
    "httpupgrade": _httpupgrade,
    "grpc": _grpc,
    "kcp": _kcp,
    "xhttp": _xhttp,
}


def _masks(stream: Dict[str, Any], layer: str) -> List[Dict[str, Any]]:
    masks = []
    for mask in map(_dict, _list(_dict(stream.get("finalmask")).get(layer))):
        kind = _text(mask.get("type"))
        if kind not in FINALMASK_TYPES[layer]:
            continue
        settings = _shared(_dict(mask.get("settings")))
        if kind == "xmc":
            # The server's player list names other customers
            for name, value in settings.items():
                if name.lower() == "yggdrasil":
                    for allow in [k for k in _dict(value) if k.lower() == "allow"]:
                        del value[allow]
        masks.append(_filled({"type": kind, "settings": settings}))
    return masks


def _finalmask(stream):
    quic = _shared(_dict(_dict(stream.get("finalmask")).get("quicParams")))
    return _filled(
        {
            "tcp": _masks(stream, "tcp"),
            "udp": _masks(stream, "udp"),
            "quicParams": quic,
        }
    )


# Security


def _tls(stream):
    tls = _dict(stream.get("tlsSettings"))
    client = _dict(tls.get("settings"))
    return _filled(
        {
            "sni": _text(tls.get("serverName")),
            "alpn": _texts(tls.get("alpn")),
            "fingerprint": _text(client.get("fingerprint")),
            "ech": _text(client.get("echConfigList")),
            "pins": _texts(client.get("pinnedPeerCertSha256")),
            "verify_name": _text(client.get("verifyPeerCertByName")).strip(),
            "cipher_suites": _text(tls.get("cipherSuites")),
        }
    )


def _reality(stream):
    reality = _dict(stream.get("realitySettings"))
    client = _dict(reality.get("settings"))
    return _filled(
        {
            "sni": next(filter(str.strip, _texts(reality.get("serverNames"))), ""),
            "public_key": _text(client.get("publicKey")),
            "short_id": _first_text(reality.get("shortIds")),
            "fingerprint": _text(client.get("fingerprint")),
            "spider_x": _text(client.get("spiderX")),
            "mldsa65_verify": _text(client.get("mldsa65Verify")),
        }
    )
