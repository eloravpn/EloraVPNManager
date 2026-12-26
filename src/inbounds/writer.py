"""Writes a customer's link from the saved x-ui settings and the link's own values.

The formats follow 3x-ui v3.13.0. Nothing here reads the database, and `params`
(what `read_inbound` returns) is never changed.
"""

import base64
import hashlib
import ipaddress
import json
import re
from typing import Any, Dict, List, NamedTuple, Optional
from urllib.parse import quote, quote_plus

# control characters, and halves of a pair, which cannot be written as UTF-8
UNSAFE_TEXT = re.compile("[\x00-\x1f\x7f\ud800-\udfff]")

TYPES = ("vless", "vmess", "trojan", "shadowsocks")
SECURITIES = ("none", "tls", "reality")
NETWORKS = ("tcp", "ws", "grpc", "kcp", "httpupgrade", "xhttp")
PATH_NETWORKS = ("ws", "httpupgrade", "xhttp")
FINGERPRINTS = (
    "none",
    "chrome",
    "firefox",
    "safari",
    "ios",
    "android",
    "edge",
    "360",
    "qq",
    "random",
    "randomized",
    "randomizednoalpn",
    "unsafe",
)


class NoLink(ValueError):
    """The message is shown to the admin, so it never quotes a value."""


class Own(NamedTuple):
    """The link's own values. None means: as in x-ui."""

    address: Optional[str] = None
    port: Optional[int] = None
    security: Optional[str] = None
    network: Optional[str] = None
    sni: Optional[str] = None
    host: Optional[str] = None
    path: Optional[str] = None
    fingerprint: Optional[str] = None
    alpns: Optional[List[str]] = None
    pbk: Optional[str] = None
    sid: Optional[str] = None
    spx: Optional[str] = None


def uses_path(network: Optional[str], transport: Dict[str, Any]) -> bool:
    return network in PATH_NETWORKS or (
        network == "tcp" and transport.get("header_type") == "http"
    )


def defaults(params: Dict[str, Any], host_address: str) -> Own:
    """What each blank field means now."""
    network, security = params.get("network"), params["security"]
    transport = params.get("transport") or {}
    if not uses_path(network, transport):
        transport = {}
    values = (params.get(security) or {}) if security != "none" else {}
    fingerprint = values.get("fingerprint")
    if not fingerprint and values.get("cipher_suites"):
        fingerprint = "unsafe"
    internal = params["internal_only"]
    return Own(
        address=None if internal else params.get("address") or host_address or None,
        port=None if internal else params["port"],
        security=security,
        network=network,
        sni=values.get("sni"),
        host=transport.get("host"),
        path=transport.get("path"),
        fingerprint=fingerprint,
        alpns=values.get("alpn"),
        pbk=values.get("public_key"),
        sid=values.get("short_id"),
        spx=values.get("spider_x"),
    )


def write(
    params: Dict[str, Any],
    own: Own,
    *,
    host_address: str,
    uuid: str,
    flow: Optional[str],
    name: str,
) -> str:
    """Raises NoLink when no working link can be written."""
    kind, settings = params["protocol"], params.get("settings") or {}
    blank = defaults(params, host_address)
    address, port = own.address or blank.address, own.port or blank.port
    network, security = own.network or blank.network, own.security or blank.security
    _check(kind, settings, network, security)
    if not address or not port:
        raise NoLink(
            "The inbound listens only on its own server. "
            "Enter the address and port that customers use."
            if params["internal_only"]
            else "The address or port is missing."
        )

    transport = params.get("transport") or {} if network == blank.network else {}
    if uses_path(network, transport):
        transport = {
            **transport,
            "path": own.path or transport.get("path"),
            "host": own.host or transport.get("host"),
        }
    values = _transport(network, transport)
    values.update(_security(kind, security, params, own, uuid))
    values["fm"] = _finalmask(params.get("finalmask") or {}, network)
    if has_flow(params, network, security):
        values["flow"] = flow
    values = {key: value for key, value in values.items() if value not in (None, "")}
    # `fm` is JSON text by now, where such characters are escaped: a mask may need them
    _refuse_unsafe([address, name, uuid, settings, values])

    if kind == "vmess":
        return _vmess(values, transport, network, security, address, port, uuid, name)

    values["type"] = network
    if security != "none" or kind != "shadowsocks":
        values["security"] = security
    if "extra" in values:
        values["extra"] = _json(values["extra"])
    if kind == "vless":
        values["encryption"] = settings.get("encryption") or "none"
    if kind == "shadowsocks":
        user = _base64(f"{settings['method']}:{uuid}", url=True)
        if values.get("headerType") == "http":
            obfs = f"obfs-local;obfs=http;obfs-host={values.get('host', '')}"
            for key in ("type", "headerType", "host", "path"):
                values.pop(key, None)
            values["plugin"] = obfs
    else:
        user = quote(uuid, safe="")
    scheme = "ss" if kind == "shadowsocks" else kind
    query = "&".join(f"{k}={quote_plus(str(v))}" for k, v in sorted(values.items()))
    return (
        f"{scheme}://{user}@{_url_host(address)}:{port}?{query}#{quote(name, safe='')}"
    )


def _check(
    kind: str, settings: Dict[str, Any], network: Optional[str], security: str
) -> None:
    if kind not in TYPES:
        raise NoLink("Elora does not write links for this type yet.")
    if network not in NETWORKS:
        raise NoLink("Elora cannot write a link for this network.")
    if security not in SECURITIES:
        raise NoLink("Elora cannot write a link for this security.")
    if kind == "shadowsocks":
        if security == "reality":
            raise NoLink("Shadowsocks has no links with REALITY.")
        if not settings.get("method"):
            raise NoLink("The Shadowsocks method is missing.")
        if settings["method"].startswith("2022"):
            raise NoLink("Elora does not write links for Shadowsocks 2022 yet.")


def _transport(network: str, transport: Dict[str, Any]) -> Dict[str, Any]:
    values = {
        "headerType": transport.get("header_type"),
        "path": transport.get("path"),
        "host": transport.get("host"),
    }
    if network == "grpc":
        return {
            "serviceName": transport.get("service_name"),
            "authority": transport.get("authority"),
            "mode": "multi" if transport.get("multi_mode") else None,
        }
    if network == "kcp":
        return {
            "headerType": transport.get("header_type"),
            **{key: transport.get(key) for key in ("seed", "mtu", "tti")},
        }
    if network == "xhttp":
        extra = _accepted_extra(transport.get("extra") or {})
        values.update(
            mode=transport.get("mode"),
            x_padding_bytes=extra.get("xPaddingBytes"),
            extra=extra or None,
        )
    return values


def _security(
    kind: str, security: str, params: Dict[str, Any], own: Own, uuid: str
) -> Dict[str, Any]:
    if security == "none":
        return {}
    # x-ui's values of another security must not leak into this one
    theirs = (params.get(security) or {}) if params["security"] == security else {}
    fingerprint = own.fingerprint or theirs.get("fingerprint")
    if not fingerprint and theirs.get("cipher_suites"):
        fingerprint = "unsafe"
    values = {
        "sni": own.sni or theirs.get("sni"),
        "fp": None if fingerprint == "none" else fingerprint,
    }
    if security == "tls":
        return {
            **values,
            "alpn": ",".join(own.alpns or theirs.get("alpn") or []),
            "ech": theirs.get("ech"),
            "vcn": theirs.get("verify_name"),
            "pcs": ",".join(theirs.get("pins") or []),
            "cs": theirs.get("cipher_suites"),
        }
    public_key = own.pbk or theirs.get("public_key")
    if not public_key:
        raise NoLink("The REALITY public key is missing.")
    values.update(
        pbk=public_key,
        sid=own.sid or theirs.get("short_id"),
        spx=own.spx or _spider_path(theirs.get("spider_x") or "", uuid),
        pqv=theirs.get("mldsa65_verify"),
    )
    if kind == "vless":
        values["support-x25519mlkem768"] = "true"
    return values


def _spider_path(seed: str, uuid: str) -> str:
    # Any path works. It stays the same for one customer and differs for the next;
    # x-ui does this with its own subscription ID, which Elora does not have.
    digest = hashlib.sha256(f"{seed}|{uuid}".encode()).hexdigest()[:15]
    query = seed.partition("?")[2]
    return f"/{digest}?{query}" if query else f"/{digest}"


def has_flow(params: Dict[str, Any], network: Optional[str], security: str) -> bool:
    """x-ui removes the flow from its users where these say no: a link with it fails."""
    if params["protocol"] != "vless" or params.get("disable_flow"):
        return False
    if (params.get("settings") or {}).get("encryption"):
        return True
    return all(
        one_network == "tcp" and one_security in ("tls", "reality")
        for one_network, one_security in (
            (params.get("network"), params["security"]),
            (network, security),
        )
    )


def _vmess(values, transport, network, security, address, port, uuid, name) -> str:
    # its clients know some values by other names
    kind = values.pop("headerType", None) or "none"
    if network == "kcp":
        values["path"] = values.pop("seed", None)
    elif network == "grpc":
        values["path"] = values.pop("serviceName", None)
        kind = values.pop("mode", None) or "none"
    elif network == "xhttp":
        kind = values.get("mode") or "auto"
        values.update(values.pop("extra", None) or {})
        values["mode"] = kind
    values.update(
        v="2",
        add=address.strip("[]"),
        port=port,
        id=uuid,
        net=network,
        type=kind,
        tls=security,
        scy="auto",
        ps=name,
    )
    return "vmess://" + _base64(
        _json({key: value for key, value in values.items() if value is not None})
    )


# Values that newer Xray versions refuse, or older clients need in another form


def _is(value: Any, *names: str) -> bool:
    return isinstance(value, str) and value.lower() in names


def _without_brutal(quic: Any) -> Any:
    if isinstance(quic, dict) and _is(quic.get("congestion"), "brutal"):
        return {**quic, "congestion": "bbr"}
    return quic


def _finalmask(finalmask: Dict[str, Any], network: Any) -> Optional[str]:
    accepted = _accepted_finalmask(finalmask, network)
    return _json(accepted) if accepted else None


def _dicts(value: Any) -> List[Dict[str, Any]]:
    # settings saved by an earlier version were not checked at every depth
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _accepted_finalmask(finalmask: Dict[str, Any], network: Any) -> Dict[str, Any]:
    result = {
        "tcp": [_with_single_range(mask) for mask in _dicts(finalmask.get("tcp"))],
        "udp": _one_socket_mask(
            [_without_xdns_brutal(mask) for mask in _dicts(finalmask.get("udp"))]
        ),
        "quicParams": finalmask.get("quicParams"),
    }
    if _is(network, "xhttp", "splithttp"):
        result["quicParams"] = _without_brutal(result["quicParams"])
    return {key: value for key, value in result.items() if value}


def _with_single_range(mask: Dict[str, Any]) -> Dict[str, Any]:
    settings = mask.get("settings")
    if mask.get("type") != "fragment" or not isinstance(settings, dict):
        return mask
    settings = dict(settings)
    for one, many in (("length", "lengths"), ("delay", "delays")):
        ranges = settings.get(many)
        if one not in settings and isinstance(ranges, list) and ranges:
            if isinstance(ranges[-1], str) and ranges[-1].strip():
                settings[one] = ranges[-1]
    return {**mask, "settings": settings}


def _without_xdns_brutal(mask: Dict[str, Any]) -> Dict[str, Any]:
    settings = mask.get("settings")
    if mask.get("type") != "xdns" or not isinstance(settings, dict):
        return mask
    if not isinstance(settings.get("resolvers"), list):
        return mask
    resolvers = [
        (
            {**one, "quicConfig": _without_brutal(one["quicConfig"])}
            if isinstance(one, dict) and "quicConfig" in one
            else one
        )
        for one in settings["resolvers"]
    ]
    return {**mask, "settings": {**settings, "resolvers": resolvers}}


def _one_socket_mask(masks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Xray opens one of them, and only from the last place."""
    for kind in ("turn", "udphop"):
        found = [mask for mask in masks if mask.get("type") == kind]
        if found:
            others = [m for m in masks if m.get("type") not in ("turn", "udphop")]
            return others + [found[-1]]
    return masks


def _accepted_extra(extra: Dict[str, Any]) -> Dict[str, Any]:
    result = _with_accepted_posts(extra)
    if isinstance(result.get("downloadSettings"), dict):
        result["downloadSettings"] = _accepted_stream(result["downloadSettings"])
    return result


def _accepted_stream(stream: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(stream)
    if isinstance(result.get("finalmask"), dict):
        network = result.get("method") or result.get("network")
        result["finalmask"] = _accepted_finalmask(result["finalmask"], network)
    for name in ("xhttpSettings", "splithttpSettings"):
        if isinstance(result.get(name), dict):
            xhttp = _accepted_extra(result[name])
            if isinstance(xhttp.get("extra"), dict):
                xhttp["extra"] = _accepted_extra(xhttp["extra"])
            result[name] = xhttp
    return result


def _with_accepted_posts(xhttp: Dict[str, Any]) -> Dict[str, Any]:
    result, name = dict(xhttp), "scMaxEachPostBytes"
    match = re.fullmatch(
        r"(-?[0-9]{1,18})(?:-(-?[0-9]{1,18}))?", str(result.get(name, ""))
    )
    if match:
        ends = [int(end) for end in match.groups() if end is not None]
        # a single 0 means Xray's own default
        if min(ends) < 1 and any(ends):
            if max(ends) < 1:
                del result[name]
            else:
                result[name] = f"1-{max(ends)}"
    return result


# Text


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _base64(text: str, url: bool = False) -> str:
    data = text.encode()
    if url:
        return base64.urlsafe_b64encode(data).decode().rstrip("=")
    return base64.b64encode(data).decode()


def _url_host(address: str) -> str:
    plain = address.strip("[]")
    try:
        is_v6 = ipaddress.ip_address(plain).version == 6
    except ValueError:
        is_v6 = False
    return f"[{quote(plain, safe=':')}]" if is_v6 else quote(address, safe="")


def _refuse_unsafe(value: Any) -> None:
    if isinstance(value, dict):
        value = [*value.keys(), *value.values()]
    if isinstance(value, list):
        for item in value:
            _refuse_unsafe(item)
    elif isinstance(value, str) and UNSAFE_TEXT.search(value):
        raise NoLink("A value holds a character that no link may have.")
