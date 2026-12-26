"""Links that take their blank values from x-ui, next to pinned ones."""

import base64
import json
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

import src.inbounds.router as router
from src.accounts.models import Account
from src.database import Base
from src.hosts.check import customer_addresses
from src.inbounds.links import get_links_of_zone, name_of
from src.inbounds.models import InboundLink
from src.inbounds.schemas import InboundLinkCreate, InboundResponse, PinnedLink
from src.subscription import router as subscription
from src.users.models import User
from tests.test_inbounds_api import UUID, InboundsApiCase

SECRET = "pl4nted"
READ = {
    "protocol": "vless",
    "enable": True,
    "internal_only": False,
    "address": None,
    "port": 8443,
    "network": "ws",
    "security": "tls",
    "settings": {"encryption": "none"},
    "transport": {"path": "/x-ui", "host": "front.example.com"},
    "finalmask": {"udp": [{"type": "salamander", "settings": {"password": SECRET}}]},
    "tls": {"sni": "sni.example.com", "fingerprint": "chrome", "alpn": ["h2"]},
}


class FollowingCase(InboundsApiCase):
    def setUp(self):
        super().setUp()
        Base.metadata.create_all(
            self.engine, tables=[User.__table__, Account.__table__]
        )
        self.db.add(
            Account(
                host_zone_id=self.host.host_zone_id, uuid=UUID, email="a@example.com"
            )
        )
        self.inbound = self.add_inbound(remark="Paris WS", settings=READ)

    def add(self, **values):
        link = InboundLinkCreate(**{"inbound_id": self.inbound.id, **values})
        return router.add_link(link, db=self.db, admin=None)

    def read(self, **changes):
        self.inbound.settings = {**READ, **changes}
        self.db.commit()

    def links(self, **options):
        self.db.expire_all()
        options = {"plain": True, "info": False, **options}
        answer = subscription.sub(UUID, request=None, db=self.db, **options)
        return answer.body.decode().splitlines()

    def names(self, **options):
        return [unquote(urlsplit(link).fragment) for link in self.links(**options)]


class SubscriptionTest(FollowingCase):
    def test_a_blank_link_is_all_x_ui(self):
        self.add()
        (link,) = self.links()
        parts = urlsplit(link)
        self.assertEqual((parts.hostname, parts.port), (self.host.domain.lower(), 8443))
        self.assertEqual(unquote(parts.fragment), "Paris WS")
        found = {k: v[0] for k, v in parse_qs(parts.query).items()}
        found.pop("fm")
        self.assertEqual(
            found,
            {
                "alpn": "h2",
                "encryption": "none",
                "fp": "chrome",
                "host": "front.example.com",
                "path": "/x-ui",
                "security": "tls",
                "sni": "sni.example.com",
                "type": "ws",
            },
        )

    def test_a_change_in_x_ui_reaches_only_blank_fields(self):
        self.add(remark="Own", sni="own.example.com")
        self.read(port=2053, tls={"sni": "new.example.com"})
        (link,) = self.links()
        self.assertIn(":2053?", link)
        self.assertIn("sni=own.example.com", link)
        self.assertTrue(link.endswith("#Own"))

    def test_pinned_links_ignore_x_ui(self):
        self.add_link(self.inbound, remark="Pinned")
        before = self.links()
        self.assertEqual(len(before), 1)
        for change in (dict(enable=False), dict(port=1, security="none")):
            self.read(**change)
            self.assertEqual(self.links(), before)
        self.inbound.settings = None
        self.db.commit()
        self.assertEqual(self.links(), before)

    def test_off_in_x_ui_hides_a_following_link(self):
        self.add()
        self.read(enable=False)
        self.assertEqual(self.links(), [])

    def test_following_links_keep_the_last_copy(self):
        self.add()
        before = self.links()
        self.inbound.missing_since = self.inbound.created_at
        self.inbound.other_protocol = "trojan"
        self.db.commit()
        self.assertEqual(self.links(), before)

    def test_a_broken_link_does_not_stop_the_others(self):
        self.add(remark="a", network="kcp")
        self.add_link(self.inbound, remark="b", network=None)
        self.add_link(self.inbound, remark="c", alpn="{h2}")
        self.add_link(self.inbound, remark="d")
        self.read(protocol="wireguard", settings={"password": SECRET})
        with patch.object(subscription.logger, "warning") as warning:
            self.assertEqual(self.names(), ["d"])
        texts = [call.args[0] for call in warning.call_args_list]
        self.assertEqual(len(texts), 3)
        self.assertRegex(texts[0], r"^Link \d+ was left out: NoLink$")

    def test_order_mixes_pinned_and_following_names(self):
        self.add_link(self.inbound, remark="Z")
        self.add()
        self.add_link(self.inbound, remark="A")
        self.add(remark="Q")
        self.assertEqual(self.names(), ["A", "Paris WS", "Q", "Z"])

    def test_resolve_and_address(self):
        self.add()
        with patch("socket.gethostbyname", return_value="192.0.2.77"):
            (link,) = self.links(resolve=True)
        self.assertIn("@192.0.2.77:8443?", link)
        self.assertEqual(
            unquote(urlsplit(link).fragment), f"Paris WS {self.host.domain}"
        )
        (link,) = self.links(address="cdn.example.com")
        self.assertIn("@cdn.example.com:8443?", link)

    def test_an_asked_address_is_enough_for_an_internal_inbound(self):
        self.add(port=443)
        self.read(internal_only=True)
        self.assertEqual(self.links(resolve=True), [])
        with patch("socket.gethostbyname", return_value="192.0.2.77"):
            (link,) = self.links(resolve=True, address="cdn.example.com")
        self.assertIn("@192.0.2.77:443?", link)

    def test_q_finds_values_from_x_ui(self):
        self.add()
        for q in ("paris ws", "SNI.example", "front.example", self.host.domain):
            self.assertEqual(len(self.links(q=q)), 1, q)
        self.read(address="advertised.example.com")
        self.assertEqual(len(self.links(q="advertised")), 1)
        self.assertEqual(self.links(q=self.host.domain), [])
        self.read(security="reality", reality={"sni": "real.example.com"})
        found = get_links_of_zone(self.db, self.host.host_zone_id, "real.example")
        self.assertEqual(len(found), 1)

    def host_of(self):
        (link,) = self.links()
        return urlsplit(link).hostname

    def test_the_order_of_addresses(self):
        link = self.add()
        self.host.link_address = "cdn.example.com"
        self.db.commit()
        self.assertEqual(self.host_of(), "cdn.example.com")
        self.assertEqual(self.inbound.link_defaults["address"], "cdn.example.com")
        self.read(address="advertised.example.com")
        self.assertEqual(self.host_of(), "advertised.example.com")
        self.db.get(InboundLink, link.id).address = "own.example.com"
        self.db.commit()
        self.assertEqual(self.host_of(), "own.example.com")

    def test_a_pinned_link_ignores_the_link_address(self):
        self.add_link(self.inbound, remark="Pinned")
        before = self.links()
        self.host.link_address = "cdn.example.com"
        self.db.commit()
        self.assertEqual(self.links(), before)

    def test_q_finds_the_link_address_instead_of_the_panel_address(self):
        self.add()
        self.host.link_address = "cdn.example.com"
        self.db.commit()
        self.assertEqual(len(self.links(q="cdn.example")), 1)
        self.assertEqual(self.links(q=self.host.domain), [])

    def test_vmess_gets_an_ipv6_address_without_brackets(self):
        self.add()
        self.host.link_address = "[2001:db8::1]"
        self.read(protocol="vmess", settings={})
        (link,) = self.links()
        self.assertEqual(
            json.loads(base64.b64decode(link[len("vmess://") :]))["add"], "2001:db8::1"
        )

    def test_q_does_not_match_a_value_that_the_link_replaces(self):
        self.add(sni="own.example.com", remark="Own")
        self.assertEqual(self.links(q="sni.example"), [])
        self.assertEqual(self.links(q="Paris"), [])
        self.assertEqual(len(self.links(q="own.example")), 1)

    def test_q_never_matches_a_password(self):
        self.add()
        self.add_link(self.inbound, remark="Pinned")
        for q in (SECRET, "password", "/x-ui"):
            self.assertEqual(self.links(q=q), [])
        self.assertEqual(self.names(q="front.example"), ["Paris WS"])

    def test_q_never_confirms_a_value_that_is_not_in_the_link(self):
        self.add(security="none", network="tcp", port=443)
        self.read(internal_only=True, address="inside.example.com")
        for q in ("sni.example", "front.example", "inside"):
            links = self.links(q=q, address="cdn.example.com")
            self.assertEqual(links, [], q)
        self.read(internal_only=True)
        links = self.links(q=self.host.domain, address="cdn.example.com")
        self.assertEqual(links, [])
        self.add(security="tls", network="ws", port=443, address="a.example.com")
        for q in ("sni.example", "front.example"):
            self.assertEqual(len(self.links(q=q, address="cdn.example.com")), 1, q)


class ApiTest(FollowingCase):
    def edit(self, link, **values):
        values = {"inbound_id": self.inbound.id, **values}
        return router.modify_link(link.id, values, db=self.db, admin=None)

    def test_blank_means_null(self):
        link = self.add(
            **dict.fromkeys("remark address sni host path security".split(), ""),
            alpns=[],
            type="trojan",
        )
        columns = "remark, address, sni, host, path, security, alpn, port, pinned"
        self.assertEqual(
            self.rows(f"SELECT {columns} FROM inbound_link WHERE id = {link.id}"),
            [(None,) * 8 + (0,)],
        )

    def test_wrong_values_are_refused(self):
        for bad in (
            dict(port=0),
            dict(port=65536),
            dict(security="xtls"),
            dict(network="splithttp"),
            dict(finger_print="opera"),
            dict(alpns=["h9"]),
            dict(path="/\nx"),
            dict(sni="x" * 129),
        ):
            with self.subTest(bad), self.assertRaises(ValidationError):
                InboundLinkCreate(inbound_id=1, **bad)
            link = self.add()
            with self.subTest(bad), self.assertRaises(RequestValidationError):
                self.edit(link, **bad)

    def test_an_edit_keeps_the_kind(self):
        link = self.add()
        self.edit(link, sni=" own.example.com ")
        self.assertEqual(
            (link.pinned, link.sni, link.port), (False, "own.example.com", None)
        )
        # a form that was open while the link was switched
        with self.assertRaises(HTTPException) as raised:
            self.edit(link, sni="old.example.com", pinned=True)
        self.assertEqual(raised.exception.status_code, 409)
        pinned = self.add_link(self.inbound)
        with self.assertRaises(RequestValidationError) as raised:
            self.edit(pinned, sni="own.example.com")
        self.assertEqual(raised.exception.errors()[0]["loc"][0], "body")
        values = {name: getattr(pinned, name) for name in PinnedLink.__fields__}
        self.edit(pinned, **{**values, "develop": False, "enable": True, "sni": "n"})
        self.assertEqual((pinned.pinned, pinned.sni), (True, "n"))

    def test_a_copy_keeps_following(self):
        copy = router.copy_link(self.add().id, db=self.db, admin=None)
        self.assertEqual(
            (copy.pinned, copy.remark, copy.sni, copy.port),
            (False, "Paris WS Clone", None, None),
        )

    def test_an_internal_inbound_needs_an_address_and_a_port(self):
        self.read(internal_only=True)
        for values in ({}, dict(address="a.example.com"), dict(port=443)):
            link = InboundLinkCreate(inbound_id=self.inbound.id, **values)
            self.fails(400, router.add_link, link)
        test_only = dict(inbound_id=self.inbound.id, develop=True)
        router.add_link(InboundLinkCreate(**test_only), db=self.db, admin=None)
        hidden = self.add(enable=False)
        self.fails(400, router.modify_link, hidden.id, dict(inbound_id=self.inbound.id))
        self.edit(hidden, address="a.example.com", port=443)
        self.assertEqual(len(self.links()), 1)

    def test_the_answer_shows_defaults_preview_and_problem(self):
        good, bad = self.add(), self.add(network="kcp")
        self.db.expire_all()
        body = InboundResponse.from_orm(
            router.get_inbound(self.inbound.id, db=self.db, admin=None)
        )
        self.assertEqual(
            json.loads(body.link_defaults.json()),
            {
                "remark": "Paris WS",
                "address": self.host.domain,
                "port": 8443,
                "security": "tls",
                "network": "ws",
                "sni": "sni.example.com",
                "host": "front.example.com",
                "path": "/x-ui",
                "finger_print": "chrome",
                "alpns": ["h2"],
                "pbk": None,
                "sid": None,
                "internal_only": False,
                "uses_path": True,
            },
        )
        links = {link.id: link for link in body.links}
        self.assertIsNone(links[good.id].problem)
        self.assertEqual(links[good.id].preview, self.links()[0])
        self.assertIsNone(links[bad.id].problem)

        self.read(protocol="wireguard")
        self.db.expire_all()
        body = InboundResponse.from_orm(self.inbound)
        self.assertIn("this type", body.links[0].problem)
        self.assertIsNone(body.links[0].preview)

    def test_settings_never_reach_an_answer(self):
        planted = {
            **{key: SECRET for key in ("password", "private_key", "unknown")},
            "settings": {"method": "aes-256-gcm", "password": SECRET},
            "transport": {"path": "/x-ui", "headers": SECRET},
            "tls": {"sni": "sni.example.com", "key": SECRET},
            "finalmask": {},
        }
        self.read(protocol="shadowsocks", **planted)
        self.add()
        self.db.expire_all()
        for body in (
            InboundResponse.from_orm(self.inbound).json(),
            self.listed().json(),
            "\n".join(self.links()),
        ):
            self.assertNotIn(SECRET, body)

    def test_the_host_check_uses_what_customers_get(self):
        self.add()
        self.add(remark="Own", address="cdn.example.com", port=443, network="kcp")
        self.db.expire_all()
        self.assertEqual(
            [tuple(row) for row in customer_addresses(self.host)],
            [
                ("Paris WS", self.host.domain, 8443, False),
                ("Own", "cdn.example.com", 443, True),
            ],
        )
        self.read(internal_only=True)
        self.add_link(self.inbound, remark="Unreadable", alpn="{h2}")
        self.db.expire_all()
        self.assertEqual(len(customer_addresses(self.host)), 1)

    def test_a_name_is_never_missing(self):
        self.inbound.remark = None
        link = self.add()
        self.assertEqual(name_of(link), "")
        self.assertEqual(self.names(), [""])


del InboundsApiCase
