import base64
import copy
import json
import unittest
from urllib.parse import parse_qs, unquote, urlsplit

from src.inbounds.writer import NoLink, Own, defaults, write

UUID = "11111111-2222-4333-8444-555555555555"
USER = "YWVzLTI1Ni1nY206MTExMTExMTEtMjIyMi00MzMzLTg0NDQtNTU1NTU1NTU1NTU1"

TCP_HTTP = {"header_type": "http", "path": "/t", "host": "t.example.com"}
WS = {"path": "/w s", "host": "w.example.com"}
GRPC = {"service_name": "svc", "authority": "g.example.com", "multi_mode": True}
KCP = {"header_type": "srtp", "seed": "s&d", "mtu": 1350, "tti": 20}
XHTTP = {
    "path": "/x",
    "host": "x.example.com",
    "mode": "auto",
    "extra": {"mode": "auto", "xPaddingBytes": "100-200", "noGRPCHeader": True},
}
NETWORKS = {
    "tcp": {},
    "ws": WS,
    "httpupgrade": WS,
    "grpc": GRPC,
    "kcp": KCP,
    "xhttp": XHTTP,
}
TLS = {
    "sni": "s.example.com",
    "alpn": ["h2", "http/1.1"],
    "fingerprint": "chrome",
    "ech": "a+b=",
    "pins": ["aa", "bb"],
    "verify_name": "v.example.com",
}
REALITY = {
    "sni": "r.example.com",
    "public_key": "made-up-key",
    "short_id": "ab12",
    "fingerprint": "firefox",
    "spider_x": "/",
    "mldsa65_verify": "made-up-verify",
}


def params(kind="vless", network="tcp", security="none", **changes):
    values = {
        "protocol": kind,
        "enable": True,
        "internal_only": False,
        "address": None,
        "port": 443,
        "network": network,
        "security": security,
        **changes,
    }
    if kind == "shadowsocks":
        values.setdefault("settings", {"method": "aes-256-gcm"})
    if security != "none":
        values.setdefault(security, {"tls": TLS, "reality": REALITY}[security])
    if NETWORKS.get(network):
        values.setdefault("transport", NETWORKS[network])
    return values


def link(values, own=Own(), flow=None, name="My link", host="h.example.com", uuid=UUID):
    return write(values, own, host_address=host, uuid=uuid, flow=flow, name=name)


def query(text):
    values = parse_qs(urlsplit(text).query, keep_blank_values=True)
    return {key: value[0] for key, value in values.items()}


def vmess(text):
    assert text.startswith("vmess://")
    return json.loads(base64.b64decode(text[len("vmess://") :], validate=True))


# the part between "?" and "#", without the type's own parameters
BY_NETWORK = {
    "tcp": "type=tcp",
    "ws": "host=w.example.com&path=%2Fw+s&{s}type=ws",
    "httpupgrade": "host=w.example.com&path=%2Fw+s&{s}type=httpupgrade",
    "grpc": "authority=g.example.com&mode=multi&{s}serviceName=svc&type=grpc",
    "kcp": "headerType=srtp&mtu=1350&{s}seed=s%26d&tti=20&type=kcp",
    "xhttp": "extra=%7B%22mode%22%3A%22auto%22%2C%22noGRPCHeader%22%3Atrue%2C"
    "%22xPaddingBytes%22%3A%22100-200%22%7D&host=x.example.com&mode=auto"
    "&path=%2Fx&{s}type=xhttp&x_padding_bytes=100-200",
}
VMESS_BY_NETWORK = {
    "tcp": {"type": "none"},
    "ws": {"type": "none", "path": "/w s", "host": "w.example.com"},
    "httpupgrade": {"type": "none", "path": "/w s", "host": "w.example.com"},
    "grpc": {"type": "multi", "path": "svc", "authority": "g.example.com"},
    "kcp": {"type": "srtp", "path": "s&d", "mtu": 1350, "tti": 20},
    "xhttp": {
        "type": "auto",
        "mode": "auto",
        "path": "/x",
        "host": "x.example.com",
        "x_padding_bytes": "100-200",
        "xPaddingBytes": "100-200",
        "noGRPCHeader": True,
    },
}


class FormatTest(unittest.TestCase):
    maxDiff = None

    def test_vless_on_each_network(self):
        for network, expected in BY_NETWORK.items():
            with self.subTest(network=network):
                rest = expected.format(s="security=none&")
                if network == "tcp":
                    rest = "security=none&type=tcp"
                order = sorted(["encryption=none", *rest.split("&")])
                self.assertEqual(
                    link(params("vless", network)),
                    f"vless://{UUID}@h.example.com:443?{'&'.join(order)}#My%20link",
                )

    def test_trojan_on_each_network(self):
        for network, expected in BY_NETWORK.items():
            with self.subTest(network=network):
                rest = expected.format(s="security=none&")
                if network == "tcp":
                    rest = "security=none&type=tcp"
                self.assertEqual(
                    link(params("trojan", network)),
                    f"trojan://{UUID}@h.example.com:443?{rest}#My%20link",
                )

    def test_shadowsocks_on_each_network(self):
        for network, expected in BY_NETWORK.items():
            with self.subTest(network=network):
                self.assertEqual(
                    link(params("shadowsocks", network)),
                    f"ss://{USER}@h.example.com:443?{expected.format(s='')}#My%20link",
                )

    def test_vmess_on_each_network(self):
        for network, expected in VMESS_BY_NETWORK.items():
            with self.subTest(network=network):
                self.assertEqual(
                    vmess(link(params("vmess", network))),
                    {
                        "v": "2",
                        "add": "h.example.com",
                        "port": 443,
                        "id": UUID,
                        "scy": "auto",
                        "net": network,
                        "tls": "none",
                        "ps": "My link",
                        **expected,
                    },
                )

    def test_tls(self):
        text = (
            "alpn=h2%2Chttp%2F1.1&ech=a%2Bb%3D{e}&fp=chrome&pcs=aa%2Cbb"
            "&security=tls&sni=s.example.com&type=tcp&vcn=v.example.com#My%20link"
        )
        self.assertEqual(
            link(params("vless", security="tls")),
            f"vless://{UUID}@h.example.com:443?" + text.format(e="&encryption=none"),
        )
        for kind, user in (("trojan", UUID), ("shadowsocks", USER)):
            scheme = "ss" if kind == "shadowsocks" else kind
            self.assertEqual(
                link(params(kind, security="tls")),
                f"{scheme}://{user}@h.example.com:443?" + text.format(e=""),
            )
        found = vmess(link(params("vmess", security="tls")))
        expected = {
            "tls": "tls",
            "alpn": "h2,http/1.1",
            "ech": "a+b=",
            "fp": "chrome",
            "pcs": "aa,bb",
            "sni": "s.example.com",
            "vcn": "v.example.com",
        }
        self.assertEqual({key: found[key] for key in expected}, expected)

    def test_reality(self):
        text = (
            "fp=firefox&pbk=made-up-key&pqv=made-up-verify&security=reality&sid=ab12"
            "&sni=r.example.com&spx=%2F{spx}{x}&type=tcp#My%20link"
        )
        spx = "e5443d27a23ed04"  # sha256("/|" + UUID), the first 15 digits
        self.assertEqual(
            link(params("trojan", security="reality")),
            f"trojan://{UUID}@h.example.com:443?" + text.format(spx=spx, x=""),
        )
        self.assertEqual(
            link(params("vless", security="reality")),
            f"vless://{UUID}@h.example.com:443?encryption=none&"
            + text.format(spx=spx, x="&support-x25519mlkem768=true"),
        )
        found = vmess(link(params("vmess", security="reality")))
        self.assertEqual(
            [found[key] for key in ("tls", "pbk", "sid", "sni", "fp", "pqv", "spx")],
            [
                "reality",
                "made-up-key",
                "ab12",
                "r.example.com",
                "firefox",
                "made-up-verify",
                f"/{spx}",
            ],
        )

    def test_the_spider_path_differs_by_customer_and_keeps_the_query(self):
        seeded = params(security="reality", reality={**REALITY, "spider_x": "/a?b=c"})
        first, again = query(link(seeded))["spx"], query(link(seeded))["spx"]
        other = query(link(seeded, uuid=UUID[:-1] + "6"))["spx"]
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)
        self.assertRegex(first, r"^/[0-9a-f]{15}\?b=c$")

    def test_tcp_with_an_http_header(self):
        found = query(link(params("vless", transport=TCP_HTTP)))
        self.assertEqual(
            found,
            {
                "encryption": "none",
                "headerType": "http",
                "host": "t.example.com",
                "path": "/t",
                "security": "none",
                "type": "tcp",
            },
        )
        found = vmess(link(params("vmess", transport=TCP_HTTP)))
        self.assertEqual(
            (found["type"], found["path"], found["host"]),
            ("http", "/t", "t.example.com"),
        )
        self.assertEqual(
            query(link(params("shadowsocks", transport=TCP_HTTP))),
            {"plugin": "obfs-local;obfs=http;obfs-host=t.example.com"},
        )

    def test_vless_encryption(self):
        values = params(settings={"encryption": "mlkem.made-up"})
        self.assertEqual(query(link(values))["encryption"], "mlkem.made-up")

    def test_flow(self):
        encrypted = {"settings": {"encryption": "mlkem.made-up"}}
        for values, has_flow in (
            (params(security="tls"), True),
            (params(security="reality"), True),
            (params(), False),
            (params(network="ws", security="tls"), False),
            (params(network="ws", **encrypted), True),
            (params(security="tls", disable_flow=True), False),
            (params(network="ws", disable_flow=True, **encrypted), False),
            (params("trojan", security="reality"), False),
            (params("trojan", security="tls"), False),
            (params("shadowsocks", security="tls"), False),
        ):
            with self.subTest(values=values):
                found = query(link(values, flow="xtls-rprx-vision"))
                self.assertEqual("flow" in found, has_flow)
                self.assertNotIn("flow", query(link(values)))
        # x-ui gives no flow to the users of an inbound with TLS only in front of it
        for values, own in (
            (params(), Own(security="tls")),
            (params(network="ws", security="tls"), Own(network="tcp")),
            (params(security="tls"), Own(security="none")),
        ):
            found = query(link(values, own, flow="xtls-rprx-vision"))
            self.assertNotIn("flow", found)
        found = vmess(link(params("vmess", security="tls"), flow="xtls-rprx-vision"))
        self.assertNotIn("flow", found)


class OwnValuesTest(unittest.TestCase):
    def test_they_win_over_x_ui(self):
        own = Own(
            address="cdn.example.com",
            port=8443,
            sni="own.example.com",
            host="front.example.com",
            path="/own",
            fingerprint="safari",
            alpns=["h3"],
        )
        text = link(params(network="ws", security="tls"), own)
        self.assertEqual(urlsplit(text).netloc, f"{UUID}@cdn.example.com:8443")
        found = query(text)
        self.assertEqual(
            [found[key] for key in ("sni", "host", "path", "fp", "alpn")],
            ["own.example.com", "front.example.com", "/own", "safari", "h3"],
        )
        own = Own(pbk="own-key", sid="cd", spx="/own")
        found = query(link(params(security="reality"), own))
        self.assertEqual(
            [found[key] for key in ("pbk", "sid", "spx")], ["own-key", "cd", "/own"]
        )

    def test_address_order(self):
        values = params(address="advertised.example.com")
        self.assertEqual(urlsplit(link(values)).hostname, "advertised.example.com")
        self.assertEqual(urlsplit(link(params())).hostname, "h.example.com")

    def test_tls_in_front_of_an_inbound_without_security(self):
        own = Own(address="cdn.example.com", port=443, security="tls")
        values = params(network="ws", port=8080)
        found = query(link(values, own._replace(sni="s.example.com")))
        self.assertEqual((found["security"], found["sni"]), ("tls", "s.example.com"))
        self.assertNotIn("sni", query(link(values, own)))

    def test_values_of_another_security_do_not_leak(self):
        found = query(link(params(security="reality"), Own(security="tls")))
        self.assertEqual(
            found, {"encryption": "none", "security": "tls", "type": "tcp"}
        )
        found = query(link(params(security="tls"), Own(security="none")))
        self.assertEqual(
            found, {"encryption": "none", "security": "none", "type": "tcp"}
        )

    def test_another_network_uses_only_the_links_values(self):
        found = query(link(params(network="grpc"), Own(network="ws", path="/own")))
        self.assertEqual(
            found,
            {"encryption": "none", "path": "/own", "security": "none", "type": "ws"},
        )

        found = query(link(params(network="ws"), Own(network="xhttp")))
        self.assertNotIn("path", found)
        self.assertNotIn("host", found)

    def test_path_and_host_only_where_they_are_used(self):
        for network in ("tcp", "grpc", "kcp"):
            values = params(network=network)
            self.assertEqual(
                link(values, Own(path="/own", host="own.example.com")), link(values)
            )

    def test_fingerprint(self):
        suites = params(security="tls", tls={"cipher_suites": "A:B"})
        self.assertEqual(query(link(suites))["fp"], "unsafe")
        self.assertEqual(query(link(suites))["cs"], "A:B")
        self.assertEqual(defaults(suites, "h").fingerprint, "unsafe")
        for values in (suites, params(security="tls"), params(security="reality")):
            self.assertNotIn("fp", query(link(values, Own(fingerprint="none"))))

    def test_what_a_blank_field_means(self):
        self.assertEqual(
            defaults(params(network="ws", security="tls"), "h.example.com"),
            Own(
                "h.example.com",
                443,
                "tls",
                "ws",
                "s.example.com",
                "w.example.com",
                "/w s",
                "chrome",
                ["h2", "http/1.1"],
            ),
        )
        found = defaults(params(security="reality"), "")
        self.assertEqual((found.address, found.pbk), (None, "made-up-key"))
        found = defaults(params(network="grpc", internal_only=True), "h.example.com")
        self.assertEqual((found.address, found.port, found.path), (None, None, None))


class RefusedTest(unittest.TestCase):
    def refused(self, values, own=Own(), **options):
        with self.assertRaises(NoLink) as raised:
            link(values, own, **options)
        return str(raised.exception)

    def test_no_link_without_a_working_format(self):
        for values in (
            params("wireguard", network=None),
            params("hysteria", network="hysteria"),
            params(network="xdrive"),
            params(network=None),
            params("shadowsocks", settings={"method": "2022-blake3-aes-256-gcm"}),
            params("shadowsocks", settings={}),
            params("shadowsocks", security="reality"),
            params(security="reality", reality={"sni": "r.example.com"}),
        ):
            with self.subTest(values=values):
                self.refused(values)
        self.refused(params(), Own(security="reality"))
        self.refused(params(), host="")
        self.refused(params(port=0))

    def test_an_internal_inbound_needs_its_own_address_and_port(self):
        values = params(internal_only=True, address="shared.example.com")
        for own in (Own(), Own(address="a.example.com"), Own(port=443)):
            self.assertIn("only on its own server", self.refused(values, own))
        own = Own(address="a.example.com", port=8443)
        self.assertEqual(urlsplit(link(values, own)).port, 8443)

    def test_control_characters(self):
        for bad in ("a\nb", "a\x00", "a\x7f", "\ud800"):
            text = self.refused(params(network="ws"), Own(path=bad))
            self.assertNotIn(bad, text)
            self.refused(params(), name=bad)
            self.refused(params(), Own(address=bad))
            extra = {**XHTTP, "extra": {"headers": {"X": bad}}}
            self.refused(params(network="xhttp", transport=extra))


class EncodingTest(unittest.TestCase):
    def test_every_value_reads_back(self):
        odd = "/a b+c&d=e#f%20?\u0633\u0644\u0627\u0645"
        text = link(params(network="ws"), Own(path=odd, host=odd), name=odd)
        self.assertNotIn(" ", text)
        self.assertEqual((query(text)["path"], query(text)["host"]), (odd, odd))
        self.assertEqual(unquote(urlsplit(text).fragment), odd)
        self.assertIn("a%20b", urlsplit(text).fragment)
        found = vmess(link(params("vmess", "ws"), Own(path=odd), name=odd))
        self.assertEqual((found["path"], found["ps"]), (odd, odd))

    def test_ipv6(self):
        for address in ("2001:db8::1", "[2001:db8::1]"):
            text = link(params(), Own(address=address))
            self.assertIn("@[2001:db8::1]:443?", text)
            found = vmess(link(params("vmess"), Own(address=address)))
            self.assertEqual(found["add"], "2001:db8::1")


class AcceptedValuesTest(unittest.TestCase):
    """What x-ui changes at the moment it writes a link."""

    def mask(self, network="tcp", **finalmask):
        found = query(link(params(network=network, finalmask=finalmask)))
        return json.loads(found["fm"]) if "fm" in found else None

    def test_an_empty_mask_is_left_out(self):
        self.assertIsNone(self.mask())
        self.assertIsNone(self.mask(tcp=[], udp=[], quicParams={}))

    def test_fragment_ranges_for_older_clients(self):
        settings = {"lengths": ["1-2", "3-4"], "delays": ["5"], "packets": "tlshello"}
        found = self.mask(tcp=[{"type": "fragment", "settings": settings}])
        self.assertEqual(
            found["tcp"][0]["settings"], {**settings, "length": "3-4", "delay": "5"}
        )
        settings = {"lengths": ["1-2"], "length": "9"}
        found = self.mask(tcp=[{"type": "fragment", "settings": settings}])
        self.assertEqual(found["tcp"][0]["settings"], settings)

    def test_one_socket_mask_in_the_last_place(self):
        hop, late, turn, noise = (
            {"type": kind, "settings": {"n": number}}
            for number, kind in enumerate(("udphop", "udphop", "turn", "noise"))
        )
        self.assertEqual(self.mask(udp=[hop, noise, late])["udp"], [noise, late])
        self.assertEqual(self.mask(udp=[turn, noise, hop])["udp"], [noise, turn])
        self.assertEqual(self.mask(udp=[noise])["udp"], [noise])

    def test_brutal(self):
        quic = {"congestion": "Brutal", "up": "1"}
        fixed = {"congestion": "bbr", "up": "1"}
        self.assertEqual(self.mask("xhttp", quicParams=quic)["quicParams"], fixed)
        self.assertEqual(self.mask("kcp", quicParams=quic)["quicParams"], quic)
        xdns = {"type": "xdns", "settings": {"resolvers": [{"quicConfig": quic}, "x"]}}
        found = self.mask(udp=[xdns])["udp"][0]["settings"]["resolvers"]
        self.assertEqual(found, [{"quicConfig": fixed}, "x"])

    def test_post_sizes(self):
        for value, expected in (
            ("0-100", "1-100"),
            ("-5-100", "1-100"),
            ("100--5", "1-100"),
            (-3, None),
            ("-5--1", None),
            ("0", "0"),
            ("5-100", "5-100"),
            ("text", "text"),
        ):
            with self.subTest(value=value):
                extra = {"scMaxEachPostBytes": value}
                inner = {"xhttpSettings": {**extra, "extra": extra}}
                transport = {"extra": {**extra, "downloadSettings": inner}}
                found = query(link(params(network="xhttp", transport=transport)))
                found = json.loads(found["extra"])
                name = "scMaxEachPostBytes"
                self.assertEqual(found.get(name), expected)
                inner = found["downloadSettings"]["xhttpSettings"]
                self.assertEqual(inner.get(name), expected)
                self.assertEqual(inner["extra"].get(name), expected)

    def test_brutal_in_the_download_settings(self):
        download = {
            "network": "xhttp",
            "finalmask": {"quicParams": {"congestion": "brutal"}},
        }
        transport = {"extra": {"downloadSettings": download}}
        found = query(link(params(network="xhttp", transport=transport)))
        found = json.loads(found["extra"])["downloadSettings"]["finalmask"]
        self.assertEqual(found, {"quicParams": {"congestion": "bbr"}})

    def test_unchecked_masks_in_nested_download_settings(self):
        for masks in ({"tcp": ["x"]}, {"udp": [None]}, {"tcp": 5}, {"udp": {}}):
            with self.subTest(masks=masks):
                nested = {"extra": {"downloadSettings": {"finalmask": masks}}}
                download = {"splithttpSettings": nested}
                transport = {"extra": {"downloadSettings": download}}
                link(params(network="xhttp", transport=transport))

    def test_vmess_xhttp_without_a_mode(self):
        found = vmess(link(params("vmess", "xhttp", transport={"path": "/x"})))
        self.assertEqual((found["type"], found["mode"]), ("auto", "auto"))

    def test_params_are_not_changed(self):
        masks = {
            "tcp": [{"type": "fragment", "settings": {"lengths": ["1"]}}],
            "udp": [{"type": "turn"}, {"type": "noise"}],
            "quicParams": {"congestion": "brutal"},
        }
        extra = {"scMaxEachPostBytes": "0-9", "downloadSettings": {"finalmask": masks}}
        for kind in ("vless", "vmess"):
            values = params(
                kind,
                network="xhttp",
                security="tls",
                transport={"path": "/x", "extra": extra},
                finalmask=masks,
            )
            before = copy.deepcopy(values)
            link(values, Own(path="/own"))
            self.assertEqual(values, before)


if __name__ == "__main__":
    unittest.main()
