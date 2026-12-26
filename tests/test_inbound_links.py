"""The subscription answers stay what they were before links had their own table.

The old configs go through the real migration, and `sub()` is compared with a
frozen copy of the code that read them.
"""

import base64
import json
import socket
import unittest
from itertools import product
from types import SimpleNamespace
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, event, or_
from sqlalchemy.orm import Session

from src.activity.models import ActivityLog
from src.accounts.models import Account
from src.database import Base
from src.hosts.models import Host, HostZone
from src.inbounds.links import get_links_of_zone, is_shown, write_link
from src.inbounds.models import Inbound, InboundConfig, InboundLink
from src.inbounds.schemas import (
    InboundFingerPrint,
    InboundFlow,
    InboundNetwork,
    InboundSecurity,
    InboundType,
)
from src.subscription.router import sub
from src.subscription.service import build_legacy_status_link
from src.utils import xray
from tests.test_inbound_link_migration import load_revision

UUID = "11111111-1111-4111-8111-11111111111%d"
IPS = {"a.example.com": "192.0.2.7", "over.example.com": "192.0.2.8"}


def fake_lookup(name):
    if name not in IPS:
        raise socket.gaierror()
    return IPS[name]


# frozen copy of the code before the links table: do not change it


def _get_ip(d):
    try:
        return socket.gethostbyname(d)
    except Exception:
        return d


def _alpns(config):
    if config.alpn:
        return json.loads(config.alpn)
    return None


def _get_inbound_configs(db, host_zone_id, q):
    query = db.query(InboundConfig)
    if q:
        query = query.filter(
            or_(
                InboundConfig.remark.ilike(f"%{q}%"),
                InboundConfig.domain.ilike(f"%{q}%"),
                InboundConfig.address.ilike(f"%{q}%"),
                InboundConfig.host.ilike(f"%{q}%"),
                InboundConfig.sni.ilike(f"%{q}%"),
            )
        )
    if host_zone_id > 0:
        query = query.join(Inbound, Inbound.id == InboundConfig.inbound_id)
        query = query.join(Host, Host.id == Inbound.host_id)
        query = query.join(HostZone, HostZone.id == Host.host_zone_id)
        query = query.filter(HostZone.id == host_zone_id)
    # the id is new: equal names had no fixed order
    return query.order_by(InboundConfig.remark.asc(), InboundConfig.id).all()


def _build_inbound_links(
    inbound_configs, uuid, develop=False, address=None, resolve=False
):
    links = []
    for inbound_config in inbound_configs:
        if not (
            inbound_config.enable
            and inbound_config.inbound.enable
            and inbound_config.inbound.host.enable
            and (inbound_config.develop is not True or develop is True)
        ):
            continue

        inbound_address = address if address else inbound_config.address
        if resolve:
            inbound_address = _get_ip(inbound_address)
            remark = inbound_config.remark + " " + inbound_config.address
        else:
            remark = inbound_config.remark

        links.append(
            xray.generate_vless_config(
                address=inbound_address,
                network_type=inbound_config.network.value,
                port=inbound_config.port,
                uuid=uuid,
                host=inbound_config.host,
                sni=inbound_config.sni,
                fp=inbound_config.finger_print.value,
                path=inbound_config.path,
                security=inbound_config.security.value,
                sid=inbound_config.sid,
                pbk=inbound_config.pbk,
                spx=inbound_config.spx,
                flow=(
                    inbound_config.inbound.flow.value
                    if inbound_config.inbound.flow
                    else None
                ),
                remark=remark,
                alpns=_alpns(inbound_config),
            )
        )
    return links


# end of the frozen copy


class SameAnswersTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        models = (
            ActivityLog,
            HostZone,
            Host,
            Inbound,
            InboundConfig,
            InboundLink,
            Account,
        )
        Base.metadata.create_all(self.engine, tables=[m.__table__ for m in models])
        self.db = Session(self.engine, autoflush=False, expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.configs = 0

        # zone 3 has a row without address and port, zone 4 has no rows, and an
        # account in zone 0 gets the links of all zones
        for zone in (1, 2, 3, 4):
            self.insert(HostZone, id=zone, name=f"zone {zone}")
        for zone in range(5):
            self.insert(
                Account,
                host_zone_id=zone,
                uuid=UUID % zone,
                email=f"a{zone}@example.com",
            )
        self.insert(Host, id=1, host_zone_id=1, enable=True)
        self.insert(Host, id=2, host_zone_id=2, enable=True)
        self.insert(Host, id=3, host_zone_id=3, enable=True)
        self.insert(Host, id=4, host_zone_id=1, enable=False)
        self.insert(Host, id=5, host_zone_id=1, enable=None)
        vision = InboundFlow.xtls_rprx_vision
        self.insert(Inbound, id=1, host_id=1, key=1, enable=True, flow=None)
        self.insert(Inbound, id=2, host_id=1, key=2, enable=True, flow=vision)
        self.insert(Inbound, id=3, host_id=1, key=3, enable=False)
        self.insert(Inbound, id=4, host_id=1, key=4, enable=None)
        self.insert(Inbound, id=5, host_id=4, key=1, enable=True)
        self.insert(Inbound, id=6, host_id=5, key=1, enable=True)
        self.insert(Inbound, id=7, host_id=2, key=1, enable=True)
        self.insert(Inbound, id=8, host_id=3, key=1, enable=True)
        self.add_configs()

        revision = load_revision()
        with self.engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                revision.downgrade()
                revision.upgrade()

    def insert(self, model, **values):
        # through the table: the ORM replaces None by the default of the column
        self.db.execute(model.__table__.insert().values(**values))
        self.db.commit()

    def config(self, **changes):
        self.configs += 1
        values = dict(
            id=1000 - self.configs,
            inbound_id=1,
            remark=f"node {self.configs}",
            address="a.example.com",
            domain="d.example.com",
            host="h.example.com",
            sni="s.example.com",
            port=443,
            path="/ws?ed=2048&x=ی",
            enable=True,
            develop=False,
            type=InboundType.VLESS,
        )
        values.update(changes)
        self.insert(InboundConfig, **values)

    def add_configs(self):
        for n, (network, security, finger_print) in enumerate(
            product(InboundNetwork, InboundSecurity, InboundFingerPrint)
        ):
            self.config(
                inbound_id=1 + n % 2,
                network=network,
                security=security,
                finger_print=finger_print,
                pbk="key_-1",
                sid="ab12",
                spx="/spider x",
                type=list(InboundType)[n % len(InboundType)],
            )
        for name in ("host", "sni", "pbk", "sid", "spx", "domain"):
            for value in (None, ""):
                values = dict(pbk="key", sid="ab", spx="/", security="reality")
                values[name] = value
                self.config(**values)
        for alpn in (None, "", "[]", "null", '["h2"]', '["h3", "h2", "http/1.1"]'):
            self.config(alpn=alpn)
        self.config(remark="آلمان 🇩🇪 #1 50%", path="")
        self.config(remark="")
        self.config(remark="off", enable=False)
        self.config(remark="null enable", enable=None)
        self.config(remark="null develop", develop=None)
        self.config(remark="develop", develop=True)
        self.config(remark="develop, off", develop=True, enable=False)
        for inbound_id in (3, 4, 5, 6):
            self.config(remark=f"inbound {inbound_id}", inbound_id=inbound_id)
        self.config(remark="unknown", address="unknown.example.com")
        self.config(remark="in-REMARK")
        for name in ("address", "domain", "host", "sni"):
            self.config(**{name: f"in-{name}.example.com"})
        # the ids fall, so the second one comes first
        self.config(remark="equal", path="/second")
        self.config(remark="equal", path="/first")
        self.config(remark="zone 2", inbound_id=7)
        self.config(remark="nothing", inbound_id=8, address=None, port=None)
        self.config(remark="no inbound", inbound_id=None, enable=False)

    def check(self, zone, develop=False, address=None, resolve=False, q=None, **other):
        account = self.db.query(Account).filter_by(host_zone_id=zone).one()
        rows = _build_inbound_links(
            _get_inbound_configs(self.db, zone, q),
            account.uuid,
            develop=develop,
            address=address,
            resolve=resolve,
        )
        count = len(rows)
        if other.get("info") is not False:  # without a user agent it is shown
            rows.insert(0, build_legacy_status_link(account))
        text = "\n".join(rows) + "\n" if rows else ""
        body = sub(
            account.uuid,
            request=None,
            develop=develop,
            address=address,
            resolve=resolve,
            q=q,
            db=self.db,
            **other,
        ).body
        if not other.get("plain"):
            body = base64.b64decode(body, validate=True)
        self.assertEqual(body.decode("utf-8"), text)
        return count

    def test_the_old_rows_hold_null(self):
        for name in ("enable", "develop", "host", "address", "port"):
            column = getattr(InboundConfig, name)
            for query in (column, getattr(InboundLink, name)):
                rows = self.db.query(query).filter(query.is_(None)).all()
                self.assertTrue(rows, query)

    def test_every_option_in_every_zone(self):
        with patch("socket.gethostbyname", fake_lookup):
            for zone, develop, address, resolve, plain, info in product(
                (0, 1, 2, 3, 4),
                (False, True),
                (None, "", "over.example.com"),
                (False, True),
                (False, True),
                (None, False, True),
            ):
                if resolve and zone in (0, 3):
                    continue  # a row without an address fails, see below
                options = dict(develop=develop, address=address, resolve=resolve)
                with self.subTest(zone=zone, plain=plain, info=info, **options):
                    self.check(zone, plain=plain, info=info, **options)

    def test_the_number_of_links(self):
        shown = self.check(1, plain=True, info=False)
        self.assertEqual(shown, self.configs - 11)
        self.assertEqual(self.check(1, plain=True, info=False, develop=True), shown + 1)
        self.assertEqual(self.check(0, plain=True, info=False), shown + 2)
        self.assertEqual(self.check(2, plain=True, info=False), 1)
        self.assertEqual(self.check(3, plain=True, info=False), 1)
        self.assertEqual(self.check(4, plain=True, info=False), 0)

    def test_search(self):
        for q, count in (
            ("in-remark", 1),
            ("IN-address", 1),
            ("in-domain", 1),
            ("in-host", 1),
            ("in-sni", 1),
            ("in-", 5),
            ("آلمان", 1),
            ("not there", 0),
        ):
            with self.subTest(q):
                self.assertEqual(self.check(1, q=q, plain=True, info=False), count)
        for q in ("", "%", "_", "50%", "\\", "'"):
            with self.subTest(q):
                self.check(1, q=q, size=5)

    def test_equal_names_come_in_the_order_of_their_ids(self):
        body = sub(
            UUID % 1, request=None, plain=True, info=False, q="equal", db=self.db
        ).body.decode()
        self.assertLess(body.index("path=/first"), body.index("path=/second"))
        self.assertEqual(self.check(1, q="equal", plain=True, info=False), 2)

    def test_a_row_that_failed_still_fails(self):
        with patch("socket.gethostbyname", fake_lookup):
            for answer in (
                lambda: self.check(3, resolve=True),
                lambda: sub(UUID % 3, request=None, resolve=True, db=self.db),
            ):
                self.assertRaises(TypeError, answer)

    def test_one_query_loads_the_links(self):
        self.db.expunge_all()
        statements = []
        event.listen(
            self.engine,
            "before_cursor_execute",
            lambda conn, cursor, statement, *rest: statements.append(statement),
        )
        links = get_links_of_zone(self.db, 1)
        self.assertTrue([link for link in links if is_shown(link)])
        self.assertEqual(len(statements), 1, statements)


class LinkTest(unittest.TestCase):
    def test_a_link_without_a_setting_is_not_written(self):
        # the old columns could not be empty; "security=None" would be a broken link
        values = dict(
            network="ws", security="tls", finger_print="none", path="/", port=443
        )
        inbound = SimpleNamespace(flow=None)
        empty = dict.fromkeys(("host", "sni", "sid", "pbk", "spx", "alpns"))
        good = SimpleNamespace(inbound=inbound, **empty, **values)
        self.assertIn("security=tls", write_link(good, UUID % 1, "a", "b"))
        for name in ("network", "security", "finger_print"):
            with self.subTest(name), self.assertRaises(ValueError):
                bad = SimpleNamespace(
                    inbound=inbound, **empty, **{**values, name: None}
                )
                write_link(bad, UUID % 1, "a", "b")

    def test_alpns_are_saved_as_json(self):
        link = InboundLink(alpns=["h2", "h3"])
        self.assertEqual(link.alpn, '["h2", "h3"]')
        self.assertEqual(link.alpns, ["h2", "h3"])
        link.alpns = None
        self.assertIsNone(link.alpn)


if __name__ == "__main__":
    unittest.main()
