import copy
import json
import unittest

from src.inbounds.remote import RemoteInbound, UnreadableInbound, read_inbound

SECRETS = {
    "privateKey": "SECRET-1",
    "mldsa65Seed": "SECRET-2",
    "decryption": "SECRET-3",
    "secretKey": "SECRET-4",
    "private_key": "SECRET-5",
}
CERTIFICATES = [
    {
        "certificateFile": "/SECRET/cert.pem",
        "keyFile": "/SECRET/key.pem",
        "certificate": ["SECRET-CERT"],
        "key": ["SECRET-KEY"],
    }
]
CLIENTS = [{"id": "SECRET-ID", "email": "SECRET-USER", "password": "SECRET-PASS"}]
FIXED = {
    "protocol",
    "enable",
    "internal_only",
    "disable_flow",
    "address",
    "port",
    "network",
    "security",
}

# What x-ui returns for TLS and REALITY, with server values around the shared ones
TLS = {
    **SECRETS,
    "serverName": "tls.example.com",
    "alpn": ["h2", "http/1.1"],
    "cipherSuites": "TLS_AES_128_GCM_SHA256",
    "certificates": CERTIFICATES,
    "echServerKeys": "SECRET-ECH",
    "settings": {
        **SECRETS,
        "fingerprint": "chrome",
        "echConfigList": "ech-list",
        "pinnedPeerCertSha256": ["pin-1", "", "pin-2"],
        "verifyPeerCertByName": " cert.example.com ",
    },
}
TLS_READ = {
    "sni": "tls.example.com",
    "alpn": ["h2", "http/1.1"],
    "fingerprint": "chrome",
    "ech": "ech-list",
    "pins": ["pin-1", "pin-2"],
    "verify_name": "cert.example.com",
    "cipher_suites": "TLS_AES_128_GCM_SHA256",
}
REALITY = {
    **SECRETS,
    "target": "SECRET-TARGET:443",
    "serverNames": ["one.example.com", "two.example.com"],
    "shortIds": ["ab12", "cd34"],
    "settings": {
        **SECRETS,
        "publicKey": "reality-public",
        "fingerprint": "firefox",
        "spiderX": "/spider",
        "mldsa65Verify": "verify-key",
    },
}
REALITY_READ = {
    "sni": "one.example.com",
    "public_key": "reality-public",
    "short_id": "ab12",
    "fingerprint": "firefox",
    "spider_x": "/spider",
    "mldsa65_verify": "verify-key",
}
AWG_SERVER = {
    "mtu": 1420,
    "primaryDns": "192.0.2.53",
    "secondaryDns": "192.0.2.54",
    "clientAllowedIPs": "0.0.0.0/0",
    "jc": 0,
    "jmin": 40,
    "jmax": 70,
    "s1": 15,
    "s2": 16,
    "s3": 0,
    "s4": 12,
    "h1": "1-5",
    "h2": "6",
    "h3": "7",
    "h4": "8",
    "i1": "<b 0x01>",
    "i2": "<b 0x02>",
    "i3": "<b 0x03>",
    "i4": "<b 0x04>",
    "i5": "<b 0x05>",
    "headerProtectionKey": "header-key",
    "contentPaddingAddition": "1-9",
    "rekeyAfterTime": "120",
    "rekeyTimeout": "5",
    "rejectAfterTime": "180",
    "keepaliveTimeout": "10",
    "maxHandshakeAttempts": "18",
    "randomTrailers": True,
    "disableCookies": False,
    "publicKey": "awg-public",
}


def _inbound(protocol, settings=None, stream=None, **fields):
    """An x-ui inbound with server values planted at every level."""
    return {
        "id": 7,
        "remark": "Office",
        "protocol": protocol,
        "port": 443,
        "enable": True,
        "listen": "",
        "shareAddr": "",
        "shareAddrStrategy": "node",
        "clientStats": [{"email": "SECRET-USER"}],
        "sniffing": {"enabled": True, "note": "SECRET-SNIFF"},
        **SECRETS,
        "settings": {**SECRETS, "clients": CLIENTS, **(settings or {})},
        "streamSettings": {**SECRETS, **(stream or {})},
        **fields,
    }


def _params(protocol, network=None, security="none", **groups):
    return {
        "protocol": protocol,
        "enable": True,
        "internal_only": False,
        "disable_flow": False,
        "address": None,
        "port": 443,
        "network": network,
        "security": security,
        **groups,
    }


# name -> (x-ui inbound, its /options row, the expected params)
EXAMPLES = {
    "vless reality": (
        _inbound(
            "vless",
            {"encryption": "mlkem768x25519plus.native.0rtt.key"},
            {
                "network": "tcp",
                "security": "reality",
                "tcpSettings": {**SECRETS, "header": {"type": "none"}},
                "realitySettings": REALITY,
                "tlsSettings": {"serverName": "SECRET-STALE"},
            },
        ),
        None,
        _params(
            "vless",
            "tcp",
            "reality",
            settings={"encryption": "mlkem768x25519plus.native.0rtt.key"},
            reality=REALITY_READ,
        ),
    ),
    "vless without encryption": (
        _inbound(
            "vless",
            {"encryption": "none"},
            {
                "network": "tcp",
                "security": "none",
                "tlsSettings": {"serverName": "SECRET-STALE"},
                "realitySettings": {"serverNames": ["SECRET-STALE"]},
            },
        ),
        None,
        _params("vless", "tcp"),
    ),
    "vmess tcp http": (
        _inbound(
            "vmess",
            {},
            {
                "network": "tcp",
                "tcpSettings": {
                    "header": {
                        "type": "http",
                        "request": {
                            **SECRETS,
                            "path": ["/first", "/second"],
                            "headers": {"Host": ["request.example.com"]},
                        },
                    }
                },
            },
        ),
        None,
        _params(
            "vmess",
            "tcp",
            transport={
                "header_type": "http",
                "path": "/first",
                "host": "request.example.com",
            },
        ),
    ),
    "tcp http takes the response host first": (
        _inbound(
            "vmess",
            {},
            {
                "network": "tcp",
                "tcpSettings": {
                    "header": {
                        "type": "http",
                        "request": {"headers": {"Host": ["request.example.com"]}},
                        "response": {"headers": {"host": "response.example.com"}},
                    }
                },
            },
        ),
        None,
        _params(
            "vmess",
            "tcp",
            transport={"header_type": "http", "host": "response.example.com"},
        ),
    ),
    "trojan ws tls": (
        _inbound(
            "trojan",
            {},
            {
                "network": "ws",
                "security": "tls",
                "wsSettings": {
                    **SECRETS,
                    "path": "/ws",
                    "host": "own.example.com",
                    "headers": {"Host": "header.example.com"},
                },
                "tlsSettings": TLS,
            },
        ),
        None,
        _params(
            "trojan",
            "ws",
            "tls",
            transport={"path": "/ws", "host": "own.example.com"},
            tls=TLS_READ,
        ),
    ),
    "httpupgrade with the host in a header": (
        _inbound(
            "vless",
            {},
            {
                "network": "httpupgrade",
                "httpupgradeSettings": {
                    "path": "/up",
                    "host": "",
                    "headers": {"hOsT": "header.example.com", "X-A": "SECRET"},
                },
            },
        ),
        None,
        _params(
            "vless",
            "httpupgrade",
            transport={"path": "/up", "host": "header.example.com"},
        ),
    ),
    "grpc": (
        _inbound(
            "trojan",
            {},
            {
                "network": "grpc",
                "security": "reality",
                "grpcSettings": {
                    **SECRETS,
                    "serviceName": "svc",
                    "authority": "grpc.example.com",
                    "multiMode": True,
                },
                "realitySettings": REALITY,
            },
        ),
        None,
        _params(
            "trojan",
            "grpc",
            "reality",
            transport={
                "service_name": "svc",
                "authority": "grpc.example.com",
                "multi_mode": True,
            },
            reality=REALITY_READ,
        ),
    ),
    "kcp": (
        _inbound(
            "vmess",
            {},
            {
                "network": "kcp",
                "kcpSettings": {
                    **SECRETS,
                    "header": {"type": "srtp"},
                    "seed": "own-seed",
                    "mtu": 1350,
                    "tti": 20,
                    "congestion": True,
                },
            },
        ),
        None,
        _params(
            "vmess",
            "kcp",
            transport={
                "header_type": "srtp",
                "seed": "own-seed",
                "mtu": 1350,
                "tti": 20,
            },
        ),
    ),
    "kcp with mkcp-legacy masks": (
        _inbound(
            "vless",
            {},
            {
                "network": "kcp",
                "kcpSettings": {"mtu": 0, "seed": "old-seed"},
                "finalmask": {
                    "udp": [
                        {"type": "mkcp-legacy", "settings": {"header": "wechat"}},
                        {"type": "mkcp-legacy", "settings": {"value": "new-seed"}},
                    ]
                },
            },
        ),
        None,
        _params(
            "vless",
            "kcp",
            transport={"header_type": "wechat-video", "seed": "new-seed"},
            finalmask={
                "udp": [
                    {"type": "mkcp-legacy", "settings": {"header": "wechat"}},
                    {"type": "mkcp-legacy", "settings": {"value": "new-seed"}},
                ]
            },
        ),
    ),
    "xhttp": (
        _inbound(
            "vless",
            {},
            {
                "network": "xhttp",
                "xhttpSettings": {
                    **SECRETS,
                    "path": "/x",
                    "host": "x.example.com",
                    "mode": "packet-up",
                    "xPaddingBytes": "100-1000",
                    "xPaddingObfsMode": True,
                    "xPaddingKey": "pad",
                    "xPaddingHeader": "X-Pad",
                    "xPaddingPlacement": "header",
                    "xPaddingMethod": "repeat-x",
                    "uplinkHTTPMethod": "PUT",
                    "sessionPlacement": "cookie",
                    "sessionIDKey": "sid",
                    "sessionIDTable": "table",
                    "sessionIDLength": "16",
                    "seqPlacement": "query",
                    "seqKey": "seq",
                    "uplinkDataPlacement": "body",
                    "uplinkDataKey": "data",
                    "scMaxEachPostBytes": "1000000",
                    "scMinPostsIntervalMs": "40",
                    "uplinkChunkSize": 4096,
                    "noGRPCHeader": True,
                    "noSSEHeader": True,
                    "scMaxBufferedPosts": 30,
                    "scStreamUpServerSecs": "20-80",
                    "serverMaxHeaderBytes": 8192,
                    "xmux": {**SECRETS, "maxConcurrency": "16-32"},
                    "downloadSettings": {
                        "address": "down.example.com",
                        "port": 443,
                        "security": "reality",
                        "realitySettings": {**SECRETS, "publicKey": "down-public"},
                        "tlsSettings": {
                            "serverName": "down.example.com",
                            "Certificates": CERTIFICATES,
                            "echServerKeys": "SECRET-ECH",
                        },
                    },
                    "headers": {"HOST": "x.example.com", "X-Tag": "one"},
                },
            },
        ),
        None,
        _params(
            "vless",
            "xhttp",
            transport={
                "path": "/x",
                "host": "x.example.com",
                "mode": "packet-up",
                "extra": {
                    "mode": "packet-up",
                    "xPaddingBytes": "100-1000",
                    "xPaddingObfsMode": True,
                    "xPaddingKey": "pad",
                    "xPaddingHeader": "X-Pad",
                    "xPaddingPlacement": "header",
                    "xPaddingMethod": "repeat-x",
                    "uplinkHTTPMethod": "PUT",
                    "sessionIDPlacement": "cookie",
                    "sessionPlacement": "cookie",
                    "sessionIDKey": "sid",
                    "sessionKey": "sid",
                    "sessionIDTable": "table",
                    "sessionIDLength": "16",
                    "seqPlacement": "query",
                    "seqKey": "seq",
                    "uplinkDataPlacement": "body",
                    "uplinkDataKey": "data",
                    "scMinPostsIntervalMs": "40",
                    "uplinkChunkSize": 4096,
                    "noGRPCHeader": True,
                    "xmux": {"maxConcurrency": "16-32"},
                    "downloadSettings": {
                        "address": "down.example.com",
                        "port": 443,
                        "security": "reality",
                        "realitySettings": {"publicKey": "down-public"},
                        "tlsSettings": {"serverName": "down.example.com"},
                    },
                    "headers": {"X-Tag": "one"},
                },
            },
        ),
    ),
    "splithttp with wrapped extra": (
        _inbound(
            "vless",
            {},
            {
                "network": "splithttp",
                "splithttpSettings": {
                    "path": "/outer",
                    "mode": "auto",
                    "xPaddingBytes": "1-2",
                    "extra": {
                        **SECRETS,
                        "path": "/inner",
                        "host": "inner.example.com",
                        "seqKey": "inner",
                        "xPaddingKey": "ignored while obfs mode is off",
                    },
                },
            },
        ),
        None,
        _params(
            "vless",
            "xhttp",
            transport={
                "path": "/outer",
                "mode": "auto",
                "extra": {"mode": "auto", "seqKey": "inner"},
            },
        ),
    ),
    "finalmask": (
        _inbound(
            "vless",
            {},
            {
                "network": "tcp",
                "finalmask": {
                    **SECRETS,
                    "tcp": [
                        {"type": "proxy-protocol", "settings": {"a": "SECRET"}},
                        {"type": "filter", "settings": {"ips": ["SECRET"]}},
                        {"type": "newmask", "settings": {"a": "SECRET"}},
                        {
                            "type": "xmc",
                            "note": "SECRET",
                            "settings": {
                                **SECRETS,
                                "password": "shared",
                                "yggdrasil": {"allow": ["SECRET"], "user": "login"},
                            },
                        },
                        {"type": "header-custom", "settings": {"clients": [["a"]]}},
                        {"type": "fragment", "settings": {}},
                    ],
                    "udp": [{"type": "filter", "settings": {"ips": ["SECRET"]}}],
                    "quicParams": {**SECRETS, "congestion": "bbr"},
                },
            },
        ),
        None,
        _params(
            "vless",
            "tcp",
            finalmask={
                "tcp": [
                    {
                        "type": "xmc",
                        "settings": {
                            "password": "shared",
                            "yggdrasil": {"user": "login"},
                        },
                    },
                    {"type": "header-custom", "settings": {"clients": [["a"]]}},
                    {"type": "fragment"},
                ],
                "quicParams": {"congestion": "bbr"},
            },
        ),
    ),
    "a transport with no link": (
        _inbound(
            "vless", {}, {"network": "xdrive", "xdriveSettings": {"token": "SECRET"}}
        ),
        None,
        _params("vless", "xdrive"),
    ),
    "shadowsocks 2022": (
        _inbound(
            "shadowsocks",
            {"method": "2022-blake3-aes-256-gcm", "password": "server-psk"},
            {"network": "tcp"},
        ),
        None,
        _params(
            "shadowsocks",
            "tcp",
            settings={"method": "2022-blake3-aes-256-gcm", "password": "server-psk"},
        ),
    ),
    "shadowsocks before 2022, with reality": (
        _inbound(
            "shadowsocks",
            {"method": "aes-256-gcm", "password": "SECRET-UNUSED"},
            {"network": "tcp", "security": "reality", "realitySettings": REALITY},
        ),
        None,
        _params("shadowsocks", "tcp", "reality", settings={"method": "aes-256-gcm"}),
    ),
    "hysteria": (
        _inbound(
            "hysteria",
            {"version": 2},
            {
                "network": "hysteria",
                "security": "tls",
                "hysteriaSettings": {**SECRETS, "auth": "SECRET"},
                "tlsSettings": TLS,
                "finalmask": {
                    "udp": [
                        {"type": "salamander", "settings": {"password": ""}},
                        {
                            "type": "salamander",
                            "settings": {
                                **SECRETS,
                                "password": "obfs-pass",
                                "packetSize": "0512-1200",
                            },
                        },
                        {
                            "type": "udphop",
                            "settings": {"remotePorts": " 20000-30000 "},
                        },
                    ],
                    "quicParams": {"udpHop": {"ports": "1-2"}},
                },
            },
        ),
        None,
        _params(
            "hysteria",
            "hysteria",
            "tls",
            settings={
                "version": 2,
                "obfs": "gecko",
                "obfs_password": "obfs-pass",
                "packet_size": "512-1200",
                "hop_ports": "20000-30000",
            },
            tls=TLS_READ,
        ),
    ),
    "hysteria 1 with the older hop setting": (
        _inbound(
            "hysteria",
            {"version": 1},
            {
                "network": "hysteria",
                "security": "tls",
                "finalmask": {
                    "udp": [
                        {
                            "type": "salamander",
                            "settings": {"password": "p", "packetSize": "9-4096"},
                        }
                    ],
                    "quicParams": {"udpHop": {"ports": "5000-6000"}},
                },
            },
        ),
        None,
        _params(
            "hysteria",
            "hysteria",
            "tls",
            settings={
                "version": 1,
                "obfs": "salamander",
                "obfs_password": "p",
                "hop_ports": "5000-6000",
            },
        ),
    ),
    "tuic from the options row": (
        _inbound("tuic", {"server": {**SECRETS, "sni": "SECRET-OLD"}}),
        {
            **SECRETS,
            "tuicServer": {
                **SECRETS,
                "certificate": "SECRET-CERT",
                "congestion_control": "cubic",
                "udp_relay_mode": "native",
                "sni": "tuic.example.com",
                "alpn": ["h3"],
            },
        },
        _params(
            "tuic",
            settings={
                "congestion_control": "cubic",
                "udp_relay_mode": "native",
                "sni": "tuic.example.com",
                "alpn": ["h3"],
            },
        ),
    ),
    "tuic from the server block": (
        _inbound(
            "tuic",
            {"server": {**SECRETS, "congestion_control": "", "sni": "a.example.com"}},
        ),
        None,
        _params("tuic", settings={"congestion_control": "bbr", "sni": "a.example.com"}),
    ),
    "tuic from flat settings": (
        _inbound("tuic", {"udp_relay_mode": "quic"}),
        None,
        _params(
            "tuic", settings={"congestion_control": "bbr", "udp_relay_mode": "quic"}
        ),
    ),
    "masque": (
        _inbound(
            "masque",
            {},
            {
                "network": "masque",
                "security": "tls",
                "masqueSettings": {**SECRETS, "path": "/masque"},
                "tlsSettings": TLS,
                "finalmask": {"udp": [{"type": "noise", "settings": {"reset": 0}}]},
            },
        ),
        None,
        _params(
            "masque",
            "masque",
            "tls",
            settings={"path": "/masque"},
            finalmask={"udp": [{"type": "noise", "settings": {"reset": 0}}]},
            tls=TLS_READ,
        ),
    ),
    "wireguard": (
        _inbound(
            "wireguard",
            {"mtu": 1420, "dns": "192.0.2.53", "peers": CLIENTS},
            {
                "finalmask": {
                    "udp": [{"type": "salamander", "settings": {"password": "p"}}]
                }
            },
        ),
        {**SECRETS, "wgPublicKey": "wg-public", "nodeAddress": "node.example.com"},
        {
            **_params(
                "wireguard",
                settings={"public_key": "wg-public", "mtu": 1420, "dns": "192.0.2.53"},
                finalmask={
                    "udp": [{"type": "salamander", "settings": {"password": "p"}}]
                },
            ),
            "address": "node.example.com",
        },
    ),
    "amneziawg from the options row": (
        _inbound("amneziawg", {"server": {"publicKey": "SECRET-OLD"}}),
        {"awgServer": {**SECRETS, "subnetIp": "SECRET-SUBNET", **AWG_SERVER}},
        _params("amneziawg", settings=AWG_SERVER),
    ),
    "amneziawg from the server block": (
        _inbound("amneziawg", {"server": {**SECRETS, "i1": "", "jc": 3}}),
        {"awgServer": None},
        _params("amneziawg", settings={"jc": 3}),
    ),
    "mtproto": (
        _inbound("mtproto", {"fakeTlsDomain": " tg.example.com ", "secret": "SECRET"}),
        None,
        _params("mtproto", settings={"domain": "tg.example.com"}),
    ),
    "mtproto without a domain": (
        _inbound("mtproto"),
        None,
        _params("mtproto", settings={"domain": "www.cloudflare.com"}),
    ),
    "http": (
        _inbound(
            "http",
            {
                "accounts": [
                    {"user": "half"},
                    {**SECRETS, "user": "first", "pass": "one"},
                    {"user": "SECRET-SECOND", "pass": "SECRET-TWO"},
                ]
            },
        ),
        None,
        _params("http", settings={"sign_in": True, "user": "first", "password": "one"}),
    ),
    "http without accounts": (
        _inbound("http", {"accounts": []}),
        None,
        _params("http", settings={"sign_in": False}),
    ),
    "http without a complete account": (
        _inbound("http", {"accounts": [{"user": "SECRET-HALF"}]}),
        None,
        _params("http", settings={"sign_in": True}),
    ),
    "mixed with sign-in": (
        _inbound(
            "mixed",
            {"auth": "password", "accounts": [{"user": "first", "pass": "one"}]},
        ),
        None,
        _params(
            "mixed", settings={"sign_in": True, "user": "first", "password": "one"}
        ),
    ),
    "mixed with sign-in but no complete account": (
        _inbound("mixed", {"auth": "password", "accounts": [{"user": "SECRET-HALF"}]}),
        None,
        _params("mixed", settings={"sign_in": True}),
    ),
    "mixed without sign-in": (
        _inbound(
            "mixed",
            {"auth": "noauth", "accounts": [{"user": "SECRET", "pass": "SECRET"}]},
        ),
        None,
        _params("mixed", settings={"sign_in": False}),
    ),
    "tunnel": (
        _inbound(
            "tunnel",
            {"address": "SECRET-TARGET"},
            {"network": "tcp", "security": "tls", "tlsSettings": TLS},
        ),
        None,
        _params("tunnel", "tcp", "tls"),
    ),
    "tun": (_inbound("tun", {"name": "SECRET"}), None, _params("tun")),
}
ALL_EXAMPLES = [(obj, option) for obj, option, _ in EXAMPLES.values()]


def _paths(value, path=()):
    if path:
        yield path
    if isinstance(value, dict):
        for key in value:
            yield from _paths(value[key], path + (key,))
    elif isinstance(value, list):
        for index in range(len(value)):
            yield from _paths(value[index], path + (index,))


class ReadInboundTests(unittest.TestCase):
    maxDiff = None

    def test_each_type_keeps_exactly_what_a_link_needs(self):
        for name, (obj, option, expected) in EXAMPLES.items():
            with self.subTest(name):
                self.assertEqual(
                    read_inbound(obj, option), RemoteInbound(7, "Office", expected)
                )

    def test_no_server_secret_survives_for_any_type(self):
        for obj, option in ALL_EXAMPLES:
            with self.subTest(obj["protocol"]):
                self.assertNotIn("SECRET", json.dumps(read_inbound(obj, option).params))

    def test_a_pasted_certificate_is_dropped_wherever_it_is(self):
        pasted = {
            "certificate": ["SECRET-CERT"],
            "certificateFile": "/SECRET/cert.pem",
            "keyFile": "/SECRET/key.pem",
        }
        stream = {
            "network": "xhttp",
            "xhttpSettings": {"xmux": {**pasted, "maxConcurrency": "1"}},
            "finalmask": {"quicParams": {**pasted, "congestion": "bbr"}},
        }
        params = read_inbound(_inbound("vless", {}, stream)).params
        self.assertEqual(params["transport"]["extra"]["xmux"], {"maxConcurrency": "1"})
        self.assertEqual(params["finalmask"], {"quicParams": {"congestion": "bbr"}})

    def test_the_masks_of_the_download_side_are_read_like_the_outer_ones(self):
        def download(settings):
            stream = {
                "network": "xhttp",
                "xhttpSettings": {"downloadSettings": settings},
            }
            params = read_inbound(_inbound("vless", {}, stream)).params
            return params["transport"]["extra"]["downloadSettings"]

        finalmask = {
            "note": "SECRET",
            "tcp": [
                {"type": "newmask", "settings": {"a": "SECRET"}},
                {
                    "type": "xmc",
                    "settings": {"yggdrasil": {"allow": ["SECRET"], "user": "login"}},
                },
            ],
            "quicParams": {**SECRETS, "congestion": "bbr"},
        }
        kept = {
            "tcp": [{"type": "xmc", "settings": {"yggdrasil": {"user": "login"}}}],
            "quicParams": {"congestion": "bbr"},
        }
        self.assertEqual(
            download({"port": 443, "finalmask": finalmask}),
            {"port": 443, "finalmask": kept},
        )
        hidden = {**finalmask, "udp": [{"type": "filter", "settings": {"ips": ["S"]}}]}
        for wrap in (
            lambda inner: {"xhttpSettings": {"downloadSettings": inner}},
            lambda inner: {"splithttpSettings": {"downloadSettings": inner}},
            lambda inner: {"xhttpSettings": {"extra": {"downloadSettings": inner}}},
            lambda inner: {"XHTTPSettings": {"DownloadSettings": inner}},
        ):
            with self.subTest(wrap({})):
                self.assertEqual(
                    download(
                        wrap(
                            wrap({"port": 1, "FinalMask": hidden, "finalmask": hidden})
                        )
                    ),
                    wrap(wrap({"port": 1, "finalmask": kept})),
                )
        for nothing in ({"finalmask": {"note": "SECRET"}}, {"FinalMask": finalmask}):
            self.assertEqual(download({"port": 443, **nothing}), {"port": 443})

    def test_the_player_list_is_dropped_in_any_case(self):
        settings = {"Yggdrasil": {"Allow": ["SECRET"], "user": "login"}}
        stream = {
            "network": "tcp",
            "finalmask": {"tcp": [{"type": "xmc", "settings": settings}]},
        }
        params = read_inbound(_inbound("vless", {}, stream)).params
        self.assertEqual(
            params["finalmask"]["tcp"][0]["settings"],
            {"Yggdrasil": {"user": "login"}},
        )

    def test_the_first_reality_name_that_is_not_blank_is_used(self):
        for names, expected in (
            (["", " ", "one.example.com", "two.example.com"], "one.example.com"),
            (["", None], None),
        ):
            stream = {
                "network": "tcp",
                "security": "reality",
                "realitySettings": {"serverNames": names, "shortIds": ["", "ab"]},
            }
            reality = read_inbound(_inbound("vless", {}, stream)).params.get("reality")
            self.assertEqual((reality or {}).get("sni"), expected)
            # a blank short ID is a real one
            self.assertNotIn("short_id", reality or {})

    def test_settings_as_text_and_as_object_read_the_same(self):
        for name, (obj, option, _) in EXAMPLES.items():
            as_text = {
                **obj,
                "settings": json.dumps(obj["settings"]),
                "streamSettings": json.dumps(obj["streamSettings"]),
            }
            with self.subTest(name):
                self.assertEqual(
                    read_inbound(as_text, option), read_inbound(obj, option)
                )

    def test_reading_does_not_change_the_reply(self):
        for name, (obj, option, _) in EXAMPLES.items():
            before = copy.deepcopy((obj, option))
            with self.subTest(name):
                read_inbound(obj, option)
                self.assertEqual((obj, option), before)

    def test_missing_null_and_blank_settings_count_as_empty(self):
        base = {"id": 1, "protocol": "vless", "port": 1, "enable": True}
        expected = RemoteInbound(1, "", {**_params("vless"), "port": 1})
        self.assertEqual(read_inbound(base), expected)
        for empty in (None, "", "  ", "null"):
            with self.subTest(repr(empty)):
                got = read_inbound({**base, "settings": empty, "streamSettings": empty})
                self.assertEqual(got, expected)

    def test_an_unknown_type_is_listed_with_no_details(self):
        got = read_inbound(
            {
                "id": 9,
                "protocol": "brandnew",
                "port": 1,
                "enable": True,
                "settings": {"x": 1},
            }
        )
        self.assertEqual(got.params["protocol"], "brandnew")
        self.assertNotIn("settings", got.params)

    def test_an_inbound_that_is_off_is_read_as_off(self):
        got = read_inbound(_inbound("vless", enable=False))
        self.assertIs(got.params["enable"], False)

    def test_a_reply_that_cannot_be_read_raises_one_known_error(self):
        good = {"id": 1, "protocol": "vless", "port": 1}
        deep = {}
        for _ in range(2000):
            deep = {"a": deep}
        downloads = {}
        for _ in range(5):  # each level would copy all levels below it
            downloads = {"finalmask": {"quicParams": {"downloadSettings": downloads}}}
        cases = (
            None,
            [],
            "text",
            {},
            {"id": 1},
            {**good, "id": True},
            {**good, "protocol": ["vless"]},
            {**good, "port": "x"},
            {**good, "port": 65536},
            {**good, "port": -1},
            {**good, "streamSettings": "{"},
            {**good, "streamSettings": "[" * 100000},
            {**good, "streamSettings": []},
            {**good, "streamSettings": "[]"},
            {**good, "settings": 5},
            {**good, "streamSettings": {"finalmask": {"quicParams": deep}}},
            {
                **good,
                "streamSettings": {
                    "network": "xhttp",
                    "xhttpSettings": {"downloadSettings": downloads},
                },
            },
        )
        for number, bad in enumerate(cases):
            with self.subTest(number), self.assertRaises(UnreadableInbound):
                read_inbound(bad)

    def test_the_error_does_not_quote_the_reply(self):
        for field in ("settings", "streamSettings"):
            with self.subTest(field), self.assertRaises(UnreadableInbound) as caught:
                read_inbound(
                    {"id": 1, "protocol": "vless", "port": 1, field: "{SECRET-1"}
                )
            self.assertNotIn("SECRET", str(caught.exception))
            self.assertIsNone(caught.exception.__context__)

    def test_a_wrong_type_anywhere_is_read_or_reported(self):
        wrong = (None, [], ["x"], [None], 7, "x", "", True, {}, {"x": 1})
        for name, (obj, option, _) in EXAMPLES.items():
            for path in _paths({"obj": obj, "option": option}):
                for value in wrong:
                    root = {"obj": copy.deepcopy(obj), "option": copy.deepcopy(option)}
                    parent = root
                    for key in path[:-1]:
                        parent = parent[key]
                    parent[path[-1]] = value
                    try:
                        got = read_inbound(root["obj"], root["option"])
                    except UnreadableInbound:
                        continue
                    except Exception as error:
                        self.fail(f"{name} {path}={value!r}: {error!r}")
                    if not FIXED <= set(got.params):
                        self.fail(f"{name} {path}={value!r}: {got.params}")
                    self.assertNotRegex(json.dumps(got.params), r"SECRET-[0-9]")

    def test_unusual_digits_are_not_a_packet_size(self):
        for size in ("²-9", "1-", "9-5", "0-5", "1-5-9", "a-b", "1-" + "9" * 5000):
            obj = _inbound(
                "hysteria",
                {},
                {
                    "finalmask": {
                        "udp": [
                            {
                                "type": "salamander",
                                "settings": {"password": "p", "packetSize": size},
                            }
                        ]
                    }
                },
            )
            with self.subTest(size[:9]):
                self.assertEqual(
                    read_inbound(obj).params["settings"],
                    {"version": 2, "obfs": "salamander", "obfs_password": "p"},
                )


class DisableFlowTests(unittest.TestCase):
    def test_only_true_turns_the_flow_off(self):
        for value, off in ((True, True), (False, False), (None, False), ("yes", False)):
            params = read_inbound(_inbound("vless", disableFlow=value)).params
            self.assertIs(params["disable_flow"], off)


class AddressTests(unittest.TestCase):
    def _read(self, node="", **fields):
        params = read_inbound(_inbound("vless", **fields), {"nodeAddress": node}).params
        return params["address"], params["internal_only"]

    def test_the_share_strategy_sets_the_order(self):
        node, listen, own = "node.example.com", "192.0.2.10", "share.example.com"
        for strategy, all_set, no_first in (
            ("node", node, listen),
            ("", node, listen),
            ("brandnew", node, listen),
            ("listen", listen, node),
            ("custom", own, node),
        ):
            fields = {"shareAddrStrategy": strategy, "shareAddr": own, "listen": listen}
            without = {
                node: {**fields, "node": ""},
                listen: {**fields, "node": node, "listen": ""},
                own: {**fields, "node": node, "shareAddr": " "},
            }[all_set]
            with self.subTest(strategy):
                self.assertEqual(self._read(node=node, **fields), (all_set, False))
                self.assertEqual(self._read(**without), (no_first, False))
        self.assertEqual(
            self._read(shareAddrStrategy="custom", listen=listen), (listen, False)
        )

    def test_a_listen_address_counts_only_when_customers_can_reach_it(self):
        for listen, address, internal in (
            ("", None, False),
            ("0.0.0.0", None, False),
            ("::", None, False),
            ("[::]", None, False),
            ("127.0.0.1", None, True),
            ("127.8.8.8", None, True),
            ("::1", None, True),
            ("[::1]", None, True),
            ("::ffff:127.0.0.1", None, True),
            ("localhost", None, True),
            ("/run/xray.sock", None, True),
            ("@xray", None, True),
            ("198.51.100.4", "198.51.100.4", False),
            ("vpn.example.com", "vpn.example.com", False),
        ):
            with self.subTest(listen):
                self.assertEqual(self._read(listen=listen), (address, internal))

    def test_a_fallback_child_with_a_public_address_is_not_internal(self):
        parent = {"masterId": 3, "path": "/x"}
        for listen, internal in (("", False), ("127.0.0.1", True)):
            self.assertEqual(
                self._read(fallbackParent=parent, listen=listen), (None, internal)
            )


if __name__ == "__main__":
    unittest.main()
