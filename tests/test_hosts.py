import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

import src.hosts.router as router
import src.inbounds.models  # noqa: F401  (Host maps a relationship to it)
import src.users.models  # noqa: F401
from src.database import Base
from src.hosts.models import Host, HostZone
from src.hosts.schemas import HostConnection, HostModify, HostResponse
from src.hosts.service import (
    PasswordRequired,
    connection_moved,
    get_hosts,
    host_search,
    update_host,
)


class HostPasswordTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine, tables=[HostZone.__table__, Host.__table__])
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        zone = HostZone(name="Zone", description="d", max_account=10, enable=True)
        self.host = Host(
            host_zone=zone,
            name="Host",
            domain="panel.example.com",
            ip="192.0.2.10",
            port=2053,
            username="admin",
            password="s3cret",
            api_path="/s/panel/api",
            enable=True,
            master=True,
        )
        self.other_zone = HostZone(
            name="Other zone", description="d", max_account=10, enable=True
        )
        other = Host(
            host_zone=self.other_zone,
            name="Other",
            domain="other.example.com",
            ip="192.0.2.20",
            port=2096,
            username="admin",
            password="s3cret",
            api_path="/s/panel/api",
            enable=True,
            master=True,
        )
        self.db.add_all([self.host, other])
        self.db.commit()

    def modify(self, **changes):
        fields = (
            "id host_zone_id name domain ip port username api_path enable master type"
        )
        data = {name: getattr(self.host, name) for name in fields.split()}
        data.update(changes)
        return HostModify(**data)

    def test_responses_never_hold_the_password(self):
        body = HostResponse.from_orm(self.host).json()
        self.assertNotIn("s3cret", body)
        self.assertNotIn('"password"', body)
        self.assertTrue(HostResponse.from_orm(self.host).has_password)
        self.host.password = ""
        self.assertFalse(HostResponse.from_orm(self.host).has_password)

    def test_connection_holds_the_password_but_does_not_print_it(self):
        conn = HostConnection.from_orm(self.host)
        self.assertEqual(conn.password, "s3cret")
        self.assertNotIn("s3cret", repr(conn))
        self.assertNotIn("s3cret", str(conn))

    def test_connection_reads_empty_columns_as_text(self):
        self.host.domain = self.host.api_path = self.host.password = None
        conn = HostConnection.from_orm(self.host)
        self.assertEqual((conn.domain, conn.api_path, conn.password), ("", "", ""))

    def test_blank_password_keeps_the_saved_one(self):
        for blank in (None, "", "  "):
            update_host(
                self.db,
                self.host,
                self.modify(name="New", enable=False, password=blank),
            )
            self.assertEqual(self.host.password, "s3cret")

    def test_a_new_password_replaces_the_saved_one(self):
        update_host(self.db, self.host, self.modify(port=2054, password="n3w"))
        self.assertEqual((self.host.port, self.host.password), (2054, "n3w"))

    def test_moving_the_connection_needs_the_password(self):
        for change in (
            {"domain": "other.example.com"},
            {"port": 2054},
            {"api_path": "/x/panel/api"},
            {"master": False},
        ):
            with self.subTest(change), self.assertRaises(PasswordRequired):
                update_host(self.db, self.host, self.modify(password="", **change))
            self.assertFalse(self.db.dirty)
            self.db.refresh(self.host)
            self.assertEqual(self.host.domain, "panel.example.com")

    def test_harmless_changes_do_not_need_it(self):
        self.assertFalse(
            connection_moved(self.host, self.modify(api_path="/s/panel/api/"))
        )
        # the domain is what the client uses
        self.assertFalse(connection_moved(self.host, self.modify(ip="192.0.2.99")))
        self.host.master = False
        self.assertFalse(connection_moved(self.host, self.modify(master=True)))

    def test_the_ip_counts_when_there_is_no_domain(self):
        self.host.domain = ""
        self.assertTrue(
            connection_moved(self.host, self.modify(domain="", ip="192.0.2.99"))
        )

    def test_the_endpoint_explains_why_the_password_is_needed(self):
        # modify_host is also the name of the zone endpoint, so go through the routes
        endpoint = next(
            r.endpoint for r in router.host_router.routes if "PUT" in r.methods
        )
        with self.assertRaises(HTTPException) as raised:
            endpoint(self.host.id, self.modify(port=2054), db=self.db, admin=None)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(
            raised.exception.detail,
            "Enter the password again: the panel address, port, path or HTTPS changed",
        )

    def test_the_zone_filter_filters(self):
        hosts, total = get_hosts(self.db, host_zone_id=self.other_zone.id)
        self.assertEqual(([h.name for h in hosts], total), (["Other"], 1))
        self.assertEqual(get_hosts(self.db)[1], 2)

    def test_the_endpoint_passes_the_zone_on(self):
        body = router.get_hosts(zone_id=self.other_zone.id, db=self.db, admin=None)
        self.assertEqual(body["total"], 1)
        # the panel sends 0 for "All"
        self.assertEqual(
            router.get_hosts(zone_id=0, db=self.db, admin=None)["total"], 2
        )

    def test_search_by_port_works_on_postgresql(self):
        # PostgreSQL has no ILIKE for an integer column; SQLite accepts it
        self.assertEqual(get_hosts(self.db, q="2053")[1], 1)
        sql = str(host_search("2053").compile(dialect=postgresql.dialect()))
        self.assertIn("CAST(host.port AS VARCHAR)", sql)


if __name__ == "__main__":
    unittest.main()
