"""Turning old pinned links into links that follow x-ui."""

from urllib.parse import parse_qs, urlsplit

from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

import src.inbounds.router as router
from src.activity.models import ActivityLog
from src.inbounds import switch
from src.inbounds.models import InboundLink
from src.inbounds.schemas import SwitchRequest
from tests.test_following_links import READ, FollowingCase

REALITY = {
    **READ,
    "network": "tcp",
    "security": "reality",
    "transport": {},
    "reality": {
        "sni": "real.example.com",
        "public_key": "key",
        "short_id": "ab",
        "spider_x": "/",
        "fingerprint": "chrome",
    },
}


def query(link):
    return {key: value[0] for key, value in parse_qs(urlsplit(link).query).items()}


class SwitchCase(FollowingCase):
    def old(self, **values):
        """A pinned link that says what x-ui says."""
        return self.add_link(
            self.inbound,
            **{
                "remark": "Paris WS",
                "address": self.host.domain,
                "port": 8443,
                "path": "/x-ui",
                "host": "front.example.com",
                "sni": "sni.example.com",
                "alpn": '["h2"]',
                **values,
            },
        )

    def own(self, link):
        """What the link would keep as its own value."""
        return switch.preview(link)["kept"]

    def preview(self, **target):
        return router.preview_switch(
            **{"link_id": None, "host_id": None, **target}, db=self.db, admin=None
        )["links"]

    def post(self, *links):
        body = SwitchRequest(links=[{"id": i, "new": new} for i, new in links])
        return router.switch_links(body, db=self.db, admin=None)


class ValuesTest(SwitchCase):
    def test_equal_values_become_blank(self):
        self.assertEqual(self.own(self.old()), {})
        link = self.old(remark="Old name", sni="own.example.com", port=443, alpn=None)
        self.assertEqual(
            self.own(link),
            {"remark": "Old name", "sni": "own.example.com", "port": 443},
        )

    def test_only_what_the_old_link_delivered_is_kept(self):
        link = self.old(pbk="key", sid="ab", spx="/x", type="trojan")
        self.assertEqual(self.own(link), {})
        self.read(network="grpc", transport={"service_name": "svc"})
        self.assertEqual(self.own(self.old(network="grpc", path="/own")), {})
        self.read(security="none")
        self.assertEqual(self.own(self.old(security="none", sni="own")), {})

    def test_reality(self):
        self.inbound.settings = REALITY
        self.db.commit()
        same = dict(
            network="tcp",
            security="reality",
            sni="real.example.com",
            pbk="key",
            sid="ab",
            spx="/",
        )
        self.assertEqual(self.own(self.old(**same)), {})
        link = self.old(**{**same, "pbk": "own", "sid": "cd", "spx": "/own"})
        self.assertEqual(self.own(link), {"pbk": "own", "sid": "cd", "spx": "/own"})

    def test_equal_values_that_x_ui_would_not_give_stay(self):
        self.inbound.settings = {**REALITY, "network": "tcp"}
        self.db.commit()
        fingerprint = REALITY["reality"]["fingerprint"]
        link = self.old(
            network="tcp", sni="real.example.com", finger_print=fingerprint, alpn=None
        )
        kept = self.own(link)
        self.assertEqual(
            (kept["security"], kept["sni"], kept["finger_print"]),
            ("tls", "real.example.com", fingerprint),
        )
        self.inbound.settings = {**READ, "network": "xhttp"}
        self.db.commit()
        link = self.old(network="ws")
        self.assertEqual(
            self.own(link),
            {"network": "ws", "path": link.path, "host": link.host},
        )

    def test_networks_that_have_a_new_name(self):
        self.assertEqual(self.own(self.old(network="splithttp"))["network"], "xhttp")
        self.assertEqual(self.own(self.old(network="http")), {})
        self.read(network="xhttp")
        link = self.old(network="splithttp", path="/own")
        self.assertEqual(self.own(link), {"path": "/own"})

    def test_fingerprint(self):
        link = self.old(finger_print="none")
        self.assertEqual(self.own(link), {"finger_print": "none"})
        self.assertNotIn("fp", query(switch.preview(link)["new"]))
        self.read(tls={"sni": "sni.example.com", "alpn": ["h2"]})
        self.assertEqual(self.own(link), {})
        self.assertEqual(self.own(self.old()), {"finger_print": "chrome"})

    def test_an_alpn_that_cannot_be_read_follows_x_ui(self):
        for alpn in ("{h2}", "5", "[null]", "[]", ""):
            self.assertEqual(self.own(self.old(alpn=alpn)), {}, alpn)

    def test_address_and_port_stay_on_an_internal_inbound(self):
        self.read(internal_only=True, address="shared.example.com")
        self.assertEqual(
            self.own(self.old()), {"address": self.host.domain, "port": 8443}
        )

    def test_problems(self):
        link = self.old()
        for change in (
            dict(settings=None),
            dict(settings=READ, missing_since=self.inbound.created_at),
            dict(missing_since=None, other_protocol="vmess"),
            dict(other_protocol=None, settings={**READ, "protocol": "wireguard"}),
        ):
            for name, value in change.items():
                setattr(self.inbound, name, value)
            self.db.commit()
            found = switch.preview(link)
            self.assertTrue(found["problem"], change)
            self.assertEqual((found["new"], found["kept"]), (None, {}))
            self.assertIn("vless://", found["old"])


class ApiTest(SwitchCase):
    def test_values_of_an_old_correct_link_survive(self):
        link = self.old(address="cdn.example.com", port=443)
        (before,) = self.links()
        (found,) = self.preview(link_id=link.id)
        self.assertEqual(self.post((link.id, found["new"])), {"switched": 1})
        (after,) = self.links()
        self.assertEqual(urlsplit(before).netloc, urlsplit(after).netloc)
        for name in ("sni", "host", "path", "type", "security", "alpn", "fp"):
            self.assertEqual(query(before)[name], query(after)[name], name)

    def test_a_switched_link_equals_the_preview(self):
        link = self.old(sni="own.example.com", develop=False, domain="search")
        (found,) = self.preview(link_id=link.id)
        self.assertEqual(self.db.query(InboundLink).count(), 1)
        self.assertTrue(link.pinned)
        self.post((link.id, found["new"]))
        self.db.expire_all()
        self.assertEqual((link.preview, link.pinned), (found["new"], False))
        self.assertEqual(
            self.db.query(ActivityLog.action).all()[-1][0], "inbound_link.switched"
        )
        self.assertEqual((link.domain, link.enable), ("search", True))
        self.assertEqual((link.port, link.type, link.remark), (None, None, None))
        self.assertEqual(self.links(), [found["new"]])
        self.fails(404, router.preview_switch, link_id=link.id)

    def test_a_host_lists_only_its_pinned_links(self):
        old = self.old()
        self.add()
        other = self.add_inbound(host_id=self.other_host.id, settings=READ)
        self.add_link(other)
        found = self.preview(host_id=self.host.id)
        self.assertEqual([one["id"] for one in found], [old.id])
        self.assertEqual(found[0]["inbound"], "Paris WS")

    def test_a_change_in_between_saves_nothing(self):
        link = self.old()
        (found,) = self.preview(link_id=link.id)
        self.read(tls={**READ["tls"], "ech": "new"})
        with self.assertRaises(router.HTTPException) as raised:
            self.post((link.id, found["new"]))
        self.assertEqual(raised.exception.status_code, 409)
        self.db.expire_all()
        self.assertTrue(link.pinned)

    def test_one_bad_link_saves_none(self):
        good, bad = self.old(), self.old()
        (found,) = self.preview(link_id=good.id)
        for other in ((bad.id, "vless://other"), (99, found["new"])):
            with self.assertRaises(router.HTTPException):
                self.post((good.id, found["new"]), other)
            self.db.expire_all()
            self.assertTrue(good.pinned)
        # a second click finds a link that already follows x-ui
        self.post((good.id, found["new"]))
        with self.assertRaises(router.HTTPException):
            self.post((good.id, found["new"]))

    def test_requests_that_are_refused(self):
        self.fails(400, router.preview_switch)
        self.fails(400, router.preview_switch, link_id=1, host_id=1)
        self.fails(404, router.preview_switch, link_id=99)
        self.fails(404, router.preview_switch, host_id=99)
        for links in ([], [{"id": 1, "new": None}], [{"id": 1, "new": "x"}] * 501):
            with self.assertRaises(ValidationError):
                SwitchRequest(links=links)

    def test_postgresql_locks_only_the_links(self):
        query = switch._pinned(self.db).with_for_update(of=InboundLink)
        sql = str(query.statement.compile(dialect=postgresql.dialect()))
        self.assertTrue(sql.endswith("FOR UPDATE OF inbound_link"), sql)


del FollowingCase, SwitchCase
