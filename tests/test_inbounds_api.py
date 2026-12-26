import json
import unittest
from datetime import datetime

from fastapi import BackgroundTasks, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

import src.hosts.service as host_service
import src.inbounds.router as router
from src.activity.models import ActivityLog
from src.accounts.models import Account
from src.admins.schemas import Admin
from src.database import Base
from src.hosts.models import Host, HostZone
from src.inbounds.models import Inbound, InboundConfig, InboundLink
from src.inbounds.schemas import (
    InboundCreate,
    InboundFlow,
    InboundLinkCreate,
    InboundLinkResponse,
    InboundModify,
    InboundResponse,
    InboundSecurity,
    InboundsResponse,
    InboundType,
    PinnedLink,
)
from src.subscription.router import sub
from src.users.models import User

UUID = "00000000-0000-4000-8000-000000000000"
VISION = InboundFlow.xtls_rprx_vision
OLD_COLUMNS = (
    "port",
    "domain",
    "request_host",
    "sni",
    "address",
    "path",
    "develop",
    "security",
)
SAVED = {
    "protocol": "shadowsocks",
    "enable": True,
    "internal_only": False,
    "address": None,
    "port": 8443,
    "network": "tcp",
    "security": "none",
    "settings": {"method": "2022-blake3-aes-128-gcm", "password": "s3cret"},
}

CONTROL = ("\x00", "\t", "\n", "\x1f", "\x7f", "\ud800", "\udfff")
NAMES = ("آلمان 🇩🇪 #1", "می\u200cخواهم", "👨\u200d👩\u200d👧", "a b", "\x80é")
SIZES = {
    name: getattr(InboundLink, name).type.length
    for name in "remark domain host sni address path pbk sid spx".split()
}


class InboundsApiCase(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        event.listen(
            self.engine,
            "connect",
            lambda connection, record: connection.execute("PRAGMA foreign_keys=ON"),
        )
        models = (ActivityLog, HostZone, Host, Inbound, InboundConfig, InboundLink)
        Base.metadata.create_all(self.engine, tables=[m.__table__ for m in models])
        self.db = Session(self.engine, autoflush=False, expire_on_commit=False)
        self.addCleanup(self.db.close)
        zone = HostZone(name="Zone", description="d", max_account=10, enable=True)
        self.host, self.other_host = (
            Host(
                host_zone=zone,
                name=name,
                domain=f"{name}.example.com",
                ip=ip,
                port=2053,
                username="admin",
                password="h0st-pass",
                api_path="/panel/api",
                enable=True,
                master=True,
            )
            for name, ip in (("Berlin", "192.0.2.10"), ("Paris", "192.0.2.20"))
        )
        self.db.add_all([self.host, self.other_host])
        self.db.commit()

    def add_inbound(self, key=1, **values):
        inbound = Inbound(
            **{"remark": f"in {key}", "host_id": self.host.id, "key": key, **values}
        )
        self.db.add(inbound)
        self.db.commit()
        return inbound

    def add_link(self, inbound, **values):
        link = InboundLink(
            **{
                "inbound_id": inbound.id,
                "remark": "link",
                "port": 443,
                "domain": "d.example.com",
                "host": "h.example.com",
                "sni": "s.example.com",
                "address": "a.example.com",
                "path": "/ws",
                "network": "ws",
                "security": "tls",
                "finger_print": "chrome",
                "type": "vless",
                **values,
            }
        )
        self.db.add(link)
        self.db.commit()
        return link

    def fails(self, status, function, *args, **kwargs):
        with self.assertRaises(HTTPException) as raised:
            function(*args, db=self.db, admin=None, **kwargs)
        self.assertEqual(raised.exception.status_code, status)

    def rows(self, sql):
        return [tuple(row) for row in self.db.execute(text(sql))]

    def listed(self, **options):
        self.db.expunge_all()
        return InboundsResponse(
            **router.get_inbounds(db=self.db, admin=None, **options)
        )


class InboundTest(InboundsApiCase):
    def create(self, **values):
        values = {"remark": "New", "host_id": self.host.id, "key": 5, **values}
        host = self.db.get(Host, values["host_id"])
        inbound = router.service.create_inbound(self.db, host, InboundCreate(**values))
        self.db.commit()
        return inbound

    def modify(self, inbound, **changes):
        fields = ("id", "remark", "host_id", "key", "type", "flow", "enable")
        values = {name: getattr(inbound, name) for name in fields}
        return InboundModify(**{**values, **changes})

    def edit(self, inbound, **changes):
        return router.modify_inbound(
            inbound.id,
            self.modify(inbound, **changes),
            BackgroundTasks(),
            db=self.db,
            admin=None,
        )

    def test_every_route_needs_an_owner(self):
        for route in router.router.routes:
            calls = [d.call for d in route.dependant.dependencies]
            self.assertIn(Admin.get_owner, calls, route.path)

    def test_a_new_inbound_fills_the_old_columns(self):
        inbound = self.create(type="trojan", flow="xtls-rprx-vision")
        self.assertEqual(
            self.rows(f"SELECT {', '.join(OLD_COLUMNS)}, type, flow FROM inbound"),
            [(0, "", "", "", "", "", 0, "default", "Trojan", "xtls_rprx_vision")],
        )
        body = InboundResponse.from_orm(inbound)
        self.assertEqual((body.port, body.network, body.security), (None, None, None))
        self.assertEqual((body.protocol, body.x_ui_state), ("trojan", "not_read"))
        self.assertTrue(body.enable)
        # one link that takes every value from x-ui
        (link,) = body.links
        self.assertEqual((link.pinned, link.enable, link.remark), (False, True, None))
        self.assertIn("not read", link.problem)

    def test_editing_leaves_the_old_columns_alone(self):
        old = dict.fromkeys(("domain", "request_host", "sni", "address", "path"), "x")
        inbound = self.add_inbound(
            port=77, develop=True, security=InboundSecurity.reality, **old
        )
        self.edit(inbound, remark="Renamed", enable=False, flow=VISION, type="vmess")
        self.assertEqual(
            self.rows(
                f"SELECT {', '.join(OLD_COLUMNS)}, remark, enable, flow, type"
                " FROM inbound"
            ),
            [
                (77, "x", "x", "x", "x", "x", 1, "reality")
                + ("Renamed", 0, "xtls_rprx_vision", "VMess")
            ],
        )

    def test_a_new_target_forgets_what_x_ui_said(self):
        inbound = self.add_inbound(
            settings=SAVED,
            missing_since=datetime(2026, 1, 1),
            other_protocol="vmess",
        )
        self.edit(inbound, remark="Renamed")
        self.assertEqual(inbound.settings, SAVED)
        self.assertTrue(inbound.missing_since and inbound.other_protocol)
        self.edit(inbound, key=50)
        self.assertEqual(
            self.rows("SELECT settings, missing_since, other_protocol FROM inbound"),
            [(None, None, None)],
        )

    def test_the_x_ui_id_changes_only_while_x_ui_does_not_have_it(self):
        off = {**SAVED, "enable": False}
        for key, (allowed, values) in enumerate(
            (
                (False, dict(settings=SAVED)),
                (False, dict(settings=off)),
                (True, dict()),
                (True, dict(settings=SAVED, missing_since=datetime(2026, 1, 1))),
                (True, dict(settings=SAVED, other_protocol="vmess")),
            )
        ):
            with self.subTest(values):
                inbound = self.add_inbound(key, **values)
                if allowed:
                    self.assertEqual(self.edit(inbound, key=key + 50).key, key + 50)
                else:
                    modify = self.modify(inbound, key=key + 50)
                    self.refuses_edit(409, inbound.id, modify)

    def refuses_edit(self, status, inbound_id, modify):
        self.fails(status, router.modify_inbound, inbound_id, modify, BackgroundTasks())

    def test_the_same_x_ui_id_twice_on_a_host(self):
        first, second = self.add_inbound(1), self.add_inbound(2)
        self.refuses_edit(409, second.id, self.modify(second, key=first.key))
        self.create(key=1, host_id=self.other_host.id)
        self.assertEqual(self.listed().total, 3)

    def test_unknown_ids(self):
        inbound = self.add_inbound()
        self.refuses_edit(404, 99, self.modify(inbound))
        for host_id in (99, self.other_host.id):  # it never moves
            self.refuses_edit(409, inbound.id, self.modify(inbound, host_id=host_id))
        self.fails(404, router.get_inbound, 99)
        self.fails(404, router.delete_inbound, 99)

    def test_the_name_must_not_be_blank(self):
        for remark in ("", "  ", None):
            for schema in (InboundCreate, InboundModify):
                with self.subTest(remark), self.assertRaises(ValidationError):
                    schema(id=1, remark=remark, host_id=1, key=1)

    def test_input_that_no_column_can_hold(self):
        for bad in (
            *(dict(remark=f"a{char}") for char in CONTROL),
            dict(remark="n" * 129),
            dict(key=-1),
            dict(key=2147483648),
        ):
            for schema in (InboundCreate, InboundModify):
                with (
                    self.subTest(bad, schema=schema.__name__),
                    self.assertRaises(ValidationError) as raised,
                ):
                    schema(**{"id": 1, "remark": "x", "host_id": 1, "key": 1, **bad})
                raised.exception.json().encode()
                self.assertNotIn("\ud800", str(raised.exception))
        for good in (
            *(dict(remark=name) for name in (*NAMES, "ی" * 128)),
            dict(key=0),
            dict(key=2147483647),
        ):
            values = {"id": 1, "remark": "x", "host_id": 1, "key": 1, **good}
            inbound = InboundModify(**values)
            self.assertEqual(
                (inbound.remark, inbound.key), (values["remark"], values["key"])
            )

    def test_state(self):
        now = datetime(2026, 1, 1)
        off = {**SAVED, "enable": False}
        for state, paused, values in (
            ("missing", True, dict(missing_since=now, other_protocol="vmess")),
            ("other_type", True, dict(other_protocol="vmess", settings=off)),
            ("not_read", False, dict()),
            ("off", False, dict(settings=off)),
            ("ok", False, dict(settings=SAVED)),
        ):
            with self.subTest(state):
                inbound = Inbound(type=InboundType.VMess, **values)
                self.assertEqual((inbound.x_ui_state, inbound.paused), (state, paused))
                protocol = "shadowsocks" if "settings" in values else "vmess"
                self.assertEqual(inbound.protocol, protocol)

    def test_the_response_shows_only_a_summary_of_the_saved_settings(self):
        inbound = self.add_inbound(settings=SAVED, port=1)
        self.add_link(inbound)
        got = router.get_inbound(inbound.id, db=self.db, admin=None)
        for body in (
            InboundResponse.from_orm(got),
            InboundResponse.from_orm(self.edit(inbound, remark="Renamed")),
            self.listed().inbounds[0],
        ):
            self.assertEqual(
                (body.port, body.network, body.security, body.protocol),
                (8443, "tcp", "none", "shadowsocks"),
            )
            self.assertEqual(
                set(json.loads(body.json())),
                set(
                    "id remark host_id host key type protocol flow enable port network"
                    " security x_ui_state off_in_x_ui missing_since other_protocol links accounts_off"
                    " link_defaults"
                    " created_at modified_at".split()
                ),
            )
            for secret in ("s3cret", "h0st-pass", "2022-blake3"):
                self.assertNotIn(secret, body.json())

    def test_search(self):
        inbound = self.add_inbound(1, remark="first name")
        self.add_inbound(2, remark="second", host_id=self.other_host.id)
        for field in ("remark", "domain", "address", "host", "sni"):
            for _ in range(2):  # both links match: still one row
                self.add_link(inbound, **{field: f"in-{field}"})
        for q in ("FIRST", "berlin", "in-remark", "in-domain", "in-address"):
            with self.subTest(q):
                body = self.listed(q=q)
                self.assertEqual([i.remark for i in body.inbounds], ["first name"])
                self.assertEqual(body.total, 1)
        self.assertEqual(self.listed(q="in-host").total, 1)
        self.assertEqual(self.listed(q="in-sni").total, 1)
        self.assertEqual(self.listed(q="not there").total, 0)

    def test_filters(self):
        self.add_inbound(1)
        self.add_inbound(2, enable=False, host_id=self.other_host.id)
        for options, names in (
            (dict(enable=1), ["in 1"]),
            (dict(enable=0), ["in 2"]),
            (dict(host_id=self.other_host.id), ["in 2"]),
            (dict(sort="remark", limit=1, offset=1), ["in 2"]),
        ):
            with self.subTest(options):
                inbounds = self.listed(**options).inbounds
                self.assertEqual([i.remark for i in inbounds], names)

    def test_sorts(self):
        day = [datetime(2026, 1, n) for n in (1, 2, 3)]
        self.add_inbound(1, remark="b", created_at=day[0], modified_at=day[2])
        self.add_inbound(2, remark="c", created_at=day[1], modified_at=day[0])
        self.add_inbound(3, remark="a", created_at=day[2], modified_at=day[1])
        for sort, names in (("created", "bca"), ("modified", "cab"), ("remark", "abc")):
            for option, expected in ((sort, names), ("-" + sort, names[::-1])):
                with self.subTest(option):
                    got = [i.remark for i in self.listed(sort=option).inbounds]
                    self.assertEqual("".join(got), expected)
        for sort in ("address", "sni", "request_host", "settings"):
            self.fails(400, router.get_inbounds, sort=sort)

    def test_equal_names_are_paged_in_a_fixed_order(self):
        for key in (5, 3, 4, 1, 2):
            self.add_inbound(key, remark="same", created_at=datetime(2026, 1, 1))
        for sort in (None, "remark", "-remark", "created", "-created"):
            with self.subTest(sort):
                pages = [
                    self.listed(
                        sort=sort, offset=n, limit=2, host_id=self.host.id
                    ).inbounds
                    for n in (0, 2, 4)
                ]
                self.assertEqual(
                    [i.id for page in pages for i in page], [1, 2, 3, 4, 5]
                )

    def test_the_number_of_queries_does_not_grow(self):
        statements = []
        event.listen(
            self.engine,
            "before_cursor_execute",
            lambda conn, cursor, statement, *rest: statements.append(statement),
        )
        counts = []
        for keys in (range(2), range(2, 20)):
            for key in keys:
                host = Host(
                    host_zone=HostZone(
                        name=f"z{key}", description="d", max_account=1, enable=True
                    ),
                    name=f"h{key}",
                    domain=f"h{key}.example.com",
                    ip=f"192.0.2.{100 + key}",
                    port=1,
                    username="",
                    api_path="",
                    enable=True,
                    master=True,
                )
                self.db.add(host)
                self.db.flush()
                self.add_link(self.add_inbound(key, host_id=host.id))
            statements.clear()
            body = self.listed()
            self.assertTrue(all(i.links[0].preview for i in body.inbounds))
            counts.append((len(body.inbounds), len(statements)))
        self.assertEqual([n for n, _ in counts], [2, 20])
        self.assertEqual(counts[0][1], counts[1][1])

    def test_deleting_removes_the_links_and_the_old_configs(self):
        for delete in (
            lambda i: router.delete_inbound(
                i.id, elora_only=True, db=self.db, admin=None
            ),
            lambda i: host_service.remove_host(self.db, i.host),
        ):
            inbound = self.add_inbound()
            self.add_link(inbound)
            self.db.add(InboundConfig(inbound_id=inbound.id, remark="old"))
            self.db.commit()
            self.db.expire_all()
            delete(inbound)
            for table in ("inbound", "inbound_link", "inbound_config"):
                self.assertEqual(self.rows(f"SELECT id FROM {table}"), [], table)
        self.assertEqual(self.rows("SELECT name FROM host"), [("Paris",)])


class LinkApiTest(InboundsApiCase):
    def setUp(self):
        super().setUp()
        self.inbound = self.add_inbound()

    def values(self, **changes):
        return {
            "remark": "Link",
            "inbound_id": self.inbound.id,
            "port": 443,
            "domain": "d.example.com",
            "host": "h.example.com",
            "sni": "s.example.com",
            "address": "a.example.com",
            "path": "/ws",
            "enable": True,
            "develop": False,
            **changes,
        }

    def stored(self, link_id):
        return self.rows(
            "SELECT network, security, finger_print, type, alpn, pinned, develop,"
            f" remark, inbound_id FROM inbound_link WHERE id = {link_id}"
        )[0]

    def create(self, **changes):
        link = PinnedLink(**self.values(**changes))
        return router.service.create_link(self.db, link)

    def copy(self, link):
        return router.copy_link(link.id, db=self.db, admin=None)

    def test_create_stores_plain_text(self):
        first = self.create()
        self.assertEqual(
            self.stored(first.id),
            ("ws", "tls", "none", "vless", None, 1, 0, "Link", self.inbound.id),
        )
        second = self.create(
            network="grpc",
            security="reality",
            finger_print="firefox",
            type="trojan",
            alpns=["h2", "http/1.1"],
        )
        self.assertEqual(
            self.stored(second.id)[:6],
            ("grpc", "reality", "firefox", "trojan", '["h2", "http/1.1"]', 1),
        )
        body = InboundLinkResponse.from_orm(second)
        self.assertEqual((body.network, body.alpns), ("grpc", ["h2", "http/1.1"]))

    def test_edit_and_move(self):
        flow = self.add_inbound(2, flow=VISION)
        link = self.create()
        changes = dict(
            inbound_id=flow.id, remark="New", security="none", alpns=["h3"], path=""
        )
        modify = self.values(**changes)
        edited = router.modify_link(link.id, modify, db=self.db, admin=None)
        self.assertEqual(
            self.stored(link.id),
            ("ws", "none", "none", "vless", '["h3"]', 1, 0, "New", flow.id),
        )
        preview = InboundLinkResponse.from_orm(edited).preview
        self.assertIn("flow=xtls-rprx-vision", preview)
        self.assertIn("path=&", preview)

    def test_copy(self):
        link = self.create(
            network="kcp", security="reality", finger_print="chrome", alpns=["h2"]
        )
        copy = self.copy(link)
        self.assertNotEqual(copy.id, link.id)
        self.assertEqual(
            self.stored(copy.id),
            ("kcp", "reality", "chrome", "vless", '["h2"]', 1, 1)
            + ("Link Clone", self.inbound.id),
        )
        same = ("port", "domain", "host", "sni", "address", "path", "enable")
        for name in same:
            self.assertEqual(getattr(copy, name), getattr(link, name), name)

    def test_copying_an_old_row_stores_no_null(self):
        texts = ("remark", "path", "address", "domain", "host", "sni")
        link = self.add_link(self.inbound, **dict.fromkeys(texts))
        self.db.execute(text("UPDATE inbound_link SET enable = NULL"))
        self.db.refresh(link)
        copy = self.copy(link)
        self.assertEqual(
            self.rows(
                f"SELECT {', '.join(texts)}, enable FROM inbound_link"
                f" WHERE id = {copy.id}"
            ),
            [(" Clone", "", "", "", "", "", 0)],
        )

    def test_the_name_of_a_copy_fits_its_column(self):
        for name in ("ی" * 128, "n" * 123, "n" * 122):
            copy = self.copy(self.add_link(self.inbound, remark=name))
            self.assertEqual(copy.remark, name[:122] + " Clone")
            self.assertEqual(len(copy.remark), 128)

    def test_a_broken_link_is_not_copied(self):
        for bad in (
            dict(network=None),
            dict(security=""),
            dict(finger_print="x"),
            dict(alpn="{h2}"),
            dict(alpn="5"),
            dict(path="/\n"),
        ):
            with self.subTest(bad):
                link = self.add_link(self.inbound, **bad)
                before = self.db.query(InboundLink).count()
                self.fails(400, router.copy_link, link.id)
                self.assertEqual(self.db.query(InboundLink).count(), before)

    def test_no_request_can_hold_a_value_that_breaks_links(self):
        link = self.create()
        for bad in (
            *(dict([(n, None)]) for n in ("path", "remark", "address", "port")),
            *(
                dict([(name, value)])
                for name in ("network", "security", "finger_print", "type")
                for value in (None, "", "unknown")
            ),
            dict(remark=""),
            dict(alpns="h2"),
            dict(alpns=["h2", "http/1.0"]),
            dict(alpns=[None]),
            dict(alpns=["http/1.1"] * 34),
            *(dict(port=port) for port in (-1, 65536)),
            *(dict([(name, "x" * (size + 1))]) for name, size in SIZES.items()),
            *(dict([(name, f"a{char}")]) for name in SIZES for char in CONTROL),
        ):
            with self.subTest(bad), self.assertRaises(RequestValidationError):
                values = self.values(**bad)
                router.modify_link(link.id, values, db=self.db, admin=None)

    def test_the_longest_and_unusual_values_are_kept(self):
        for good in (
            {name: "ی" * size for name, size in SIZES.items()},
            *(dict.fromkeys(SIZES, name) for name in NAMES),
            dict(pbk=None, sid=None, spx=None, alpns=None),
            dict(port=0, alpns=[]),
            dict(port=65535, alpns=["h2", "h3", "http/1.1"]),
        ):
            link = self.create(**good)
            for name, value in good.items():
                self.assertEqual(getattr(link, name), value, name)
        link = self.create(alpns=["http/1.1"] * 33)
        self.assertLessEqual(len(link.alpn), InboundLink.alpn.type.length)

    def test_an_old_row_can_be_sent_back_as_the_panel_does(self):
        texts = ("remark", "path", "address", "domain", "host", "sni")
        old = self.add_link(self.inbound, port=0, alpn="[]", enable=None, develop=None)
        for change in ({}, dict.fromkeys(texts[1:]), dict(alpn="{h2}"), dict(alpn="")):
            for name, value in change.items():
                setattr(old, name, value)
            self.db.commit()
            shown = (
                self.listed()
                .inbounds[0]
                .links[0]
                .dict(include=set(PinnedLink.__fields__))
            )
            sent = {
                name: ("" if name in texts else False) if value is None else value
                for name, value in shown.items()
                if value is not None or name in (*texts, "enable", "develop")
            }
            edited = router.modify_link(old.id, sent, db=self.db, admin=None)
            self.assertEqual(edited.port, 0)
            old = edited

    def test_old_rows_outside_the_limits_are_still_listed(self):
        self.inbound.key, self.inbound.remark = -5, "a\tb"
        long = {name: "x" * (size + 1) for name, size in SIZES.items()}
        self.add_link(self.inbound, **{**long, "port": 70000, "path": "/\n"})
        inbound = self.listed().inbounds[0]
        self.assertEqual((inbound.key, inbound.remark), (-5, "a\tb"))
        self.assertEqual(inbound.links[0].port, 70000)

    def test_an_alpn_that_cannot_be_read_is_shown_as_none(self):
        for alpn in ("{h2}", "5", '"h2"', '{"h2": 1}', "[null]", '["\\ud800"]'):
            with self.subTest(alpn):
                self.db.query(InboundLink).delete()
                link = self.add_link(self.inbound, alpn=alpn)
                body = self.listed()
                body.json(ensure_ascii=False).encode()
                self.assertIsNone(body.inbounds[0].links[0].alpns)
                self.assertEqual(self.stored(link.id)[4], alpn)
        self.db.query(InboundLink).delete()
        self.add_link(self.inbound, alpn='["h3", "other"]')
        self.assertEqual(self.listed().inbounds[0].links[0].alpns, ["h3", "other"])

    def test_delete(self):
        link, other = self.create(), self.create()
        router.delete_link(link.id, db=self.db, admin=None)
        self.assertEqual(self.rows("SELECT id FROM inbound_link"), [(other.id,)])

    def test_unknown_ids(self):
        link = self.create()
        unknown = InboundLinkCreate(**self.values(inbound_id=99))
        self.fails(404, router.add_link, unknown)
        modify = self.values(inbound_id=99)
        self.fails(404, router.modify_link, link.id, modify)
        self.fails(404, router.modify_link, 99, self.values())
        self.fails(404, router.copy_link, 99)
        self.fails(404, router.delete_link, 99)

    def test_the_preview_is_the_link_of_the_subscription(self):
        Base.metadata.create_all(
            self.engine, tables=[User.__table__, Account.__table__]
        )
        self.db.add(
            Account(
                host_zone_id=self.host.host_zone_id, uuid=UUID, email="a@example.com"
            )
        )
        reality = dict(security="reality", pbk="key", sid="ab", spx="/x", alpns=["h2"])
        self.create(remark="آلمان #1", **reality)
        self.create(remark="b", network="grpc")
        previews = [link.preview for link in self.listed().inbounds[0].links]
        body = sub(UUID, request=None, plain=True, info=False, db=self.db).body
        self.assertEqual(len(previews), 2)
        self.assertEqual(body.decode(), "\n".join(previews) + "\n")

    def test_a_link_that_cannot_be_written_has_no_preview(self):
        self.add_link(self.inbound, remark="a", path=None)
        self.add_link(self.inbound, remark="b", network=None)
        self.add_link(self.inbound, remark="c")
        links = self.listed().inbounds[0].links
        self.assertEqual([bool(link.preview) for link in links], [False, False, True])


if __name__ == "__main__":
    unittest.main()
