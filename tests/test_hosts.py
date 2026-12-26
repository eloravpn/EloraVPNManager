import runpy
import unittest
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import src.hosts.router as router
import src.database as database
import src.users.models  # noqa: F401
from src.accounts.models import Account
from src.activity.models import ActivityLog
from src.database import Base
from src.hosts.models import Host, HostZone
from src.hosts.schemas import (
    HostCheckRequest,
    HostConnection,
    HostCreate,
    HostModify,
    HostResponse,
)
from src.hosts.service import (
    PasswordRequired,
    PASSWORD_REQUIRED,
    connection_moved,
    create_host,
    get_hosts,
    host_search,
    update_host,
)
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.schemas import InboundFlow, InboundType


class HostPasswordTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        models = (ActivityLog, HostZone, Host, Inbound, InboundLink)
        tables = [model.__table__ for model in models]
        Base.metadata.create_all(engine, tables=tables)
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

    def test_requests_do_not_print_the_password(self):
        modify = self.modify(password="n3w")
        create = HostCreate(**modify.dict(exclude={"inbounds"}))
        for body in (modify, create):
            self.assertEqual(body.password, "n3w")
            self.assertNotIn("n3w", repr(body))
            self.assertNotIn("n3w", str(body))

    def test_the_response_shows_the_last_contact(self):
        body = HostResponse.from_orm(self.host)
        self.assertEqual((body.last_contact_at, body.last_error), (None, None))
        self.host.last_contact_at = datetime(2026, 1, 1)
        self.host.last_error = "x-ui did not answer."
        body = HostResponse.from_orm(self.host)
        self.assertEqual(body.last_contact_at, datetime(2026, 1, 1))
        self.assertEqual(body.last_error, "x-ui did not answer.")

    def test_a_host_without_a_password_can_be_renamed_and_turned_off(self):
        self.host.password = ""
        update_host(
            self.db, self.host, self.modify(name="New", enable=False, password="")
        )
        self.assertEqual((self.host.name, self.host.enable), ("New", False))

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
        # a write refuses a blank domain, old rows still have one
        modify = self.modify(ip="192.0.2.99").copy(update={"domain": ""})
        self.host.domain = ""
        self.assertTrue(connection_moved(self.host, modify))

    def test_a_missing_leading_slash_does_not_move_the_connection(self):
        self.host.api_path = "s/panel/api/"
        self.assertFalse(connection_moved(self.host, self.modify()))

    def test_a_blank_ip_is_stored_as_the_domain(self):
        for blank in (None, "", "  "):
            fields = self.modify().dict(exclude={"inbounds"})
            fields.update(
                domain=f"new{len(blank or '')}.example.com", ip=blank, password="n3w"
            )
            host = create_host(self.db, HostCreate(**fields), self.other_zone)
            self.assertEqual(host.ip, host.domain)
            self.assertIsNone(HostResponse.from_orm(host).ip)
            self.db.delete(host)
            self.db.commit()
        update_host(self.db, self.host, self.modify(ip=""))
        self.assertEqual(self.host.ip, "panel.example.com")

    def test_an_ip_that_was_the_domain_follows_it(self):
        self.host.ip = self.host.domain
        self.db.commit()
        # an old client sends back what it read
        update_host(
            self.db, self.host, self.modify(domain="a.example.com", password="n3w")
        )
        self.assertEqual(self.host.ip, "a.example.com")
        update_host(
            self.db,
            self.host,
            self.modify(domain="b.example.com", ip="192.0.2.50", password="n3w"),
        )
        self.assertEqual(self.host.ip, "192.0.2.50")
        update_host(
            self.db, self.host, self.modify(domain="c.example.com", password="n3w")
        )
        self.assertEqual(self.host.ip, "192.0.2.50")

    def test_an_edit_without_link_address_keeps_it(self):
        update_host(self.db, self.host, self.modify(link_address="cdn.example.com"))
        self.assertEqual(self.host.link_address, "cdn.example.com")
        (entry,) = self.db.query(ActivityLog).all()
        self.assertIn("link_address", str(entry.details))
        self.assertNotIn("cdn.example.com", str(entry.details))
        update_host(self.db, self.host, self.modify(name="New"))
        self.assertEqual(self.host.link_address, "cdn.example.com")
        update_host(self.db, self.host, self.modify(link_address=" "))
        self.assertIsNone(self.host.link_address)

    def request(self, schema, **changes):
        data = {
            **self.modify().dict(exclude={"inbounds"}),
            "password": "n3w",
            **changes,
        }
        return schema(**data)

    def test_addresses_and_paths_are_normalised_for_save_and_test(self):
        for given, stored in (
            (" panel.example.com ", "panel.example.com"),
            ("192.0.2.1", "192.0.2.1"),
            ("2001:db8::1", "[2001:db8::1]"),
            ("[2001:db8::1]", "[2001:db8::1]"),
            ("my_host", "my_host"),
        ):
            for schema in (HostCreate, HostModify, HostCheckRequest):
                body = self.request(schema, domain=given)
                self.assertEqual(body.domain, stored, (schema, given))
            body = self.request(HostModify, link_address=given)
            self.assertEqual(body.link_address, stored)
        for given, stored in (
            ("", ""),
            (" / ", ""),
            ("a/b/", "/a/b"),
            ("//a/b", "/a/b"),
        ):
            for schema in (HostCreate, HostModify, HostCheckRequest):
                body = self.request(schema, api_path=given)
                self.assertEqual(body.api_path, stored, (schema, given))
        self.assertIsNone(self.request(HostModify, link_address="").link_address)

    def test_refused_values(self):
        addresses = (
            "http://panel.example.com",
            "panel.example.com:2053",
            "panel.example.com/x",
            "panel example.com",
            "user@panel.example.com",
            "192.0.2.300",
            "[panel.example.com]",
            "[192.0.2.1]",
            "[2001:db8::1",
            "2001:db8::1%eth0",
            "a..example.com",
            "a" * 129,
        )
        cases = [
            (field, value)
            for field in ("domain", "link_address")
            for value in addresses
        ]
        for schema in (HostCreate, HostModify, HostCheckRequest):
            for field, value in cases:
                if schema is HostCheckRequest and field == "link_address":
                    continue
                with self.subTest((schema, value)):
                    with self.assertRaises(ValidationError):
                        self.request(schema, **{field: value})
            for field, value in (
                ("port", 0),
                ("port", 65536),
                ("api_path", "a" * 400),
                ("name", "a\nb"),
                ("username", "a\nb"),
            ):
                with self.subTest((schema, field)):
                    with self.assertRaises(ValidationError):
                        self.request(schema, **{field: value})
        for field, length in (
            ("name", 129),
            ("username", 35),
            ("password", 129),
            ("ip", 129),
            ("api_path", 400),
        ):
            for schema in (HostCreate, HostModify):
                with self.subTest((schema, field)):
                    with self.assertRaises(ValidationError):
                        self.request(schema, **{field: "a" * length})
                for text in ("a\nb", "a\x00b"):
                    with self.subTest((schema, field, text)):
                        with self.assertRaises(ValidationError) as refused:
                            self.request(schema, **{field: text})
                        self.assertNotIn(text, str(refused.exception))
        with self.assertRaises(ValidationError):
            self.request(HostCreate, domain=" ")

    def test_a_number_follows_the_same_rules_as_a_text(self):
        for schema in (HostCreate, HostModify, HostCheckRequest):
            self.assertEqual(self.request(schema, api_path=80).api_path, "/80")
            with self.assertRaises(ValidationError):
                self.request(schema, domain=5)
        with self.assertRaises(ValidationError):
            self.request(HostModify, link_address=5)

    def test_an_old_path_that_is_too_long_can_be_replaced(self):
        self.host.api_path = "/" + "a" * 500
        self.assertTrue(
            connection_moved(self.host, self.modify(api_path="/s/panel/api"))
        )

    def test_a_domain_that_is_another_hosts_ip_is_a_conflict(self):
        endpoint = next(
            r.endpoint for r in router.host_router.routes if "PUT" in r.methods
        )
        body = self.modify(domain="192.0.2.20", ip="", password="n3w")
        with self.assertRaises(HTTPException) as raised:
            endpoint(self.host.id, body, None, db=self.db, admin=None)
        self.assertEqual(raised.exception.status_code, 409)

    def test_another_way_to_sign_in_needs_its_own_password(self):
        for old, new, moved in (
            ("admin", "root", False),
            ("admin", "api_token", True),
            ("admin", " Bearer", True),
            ("API_TOKEN", "admin", True),
            ("Bearer", "api_token", False),
        ):
            with self.subTest(old=old, new=new):
                self.host.username = old
                self.assertIs(
                    connection_moved(self.host, self.modify(username=new)), moved
                )

    def test_control_characters_are_refused_but_old_rows_stay_readable(self):
        for name in ("name", "username"):
            with self.assertRaises(ValidationError):
                self.modify(**{name: "a\x1bb"})
            setattr(self.host, name, "a\x1bb")
            self.assertEqual(getattr(HostResponse.from_orm(self.host), name), "a\x1bb")
            setattr(self.host, name, "ok")

    def test_a_response_never_fails_on_an_old_row(self):
        for name in "name domain port username ip api_path enable master".split():
            setattr(self.host, name, None)
        self.host.link_address = "http://odd value:1/" + "a" * 200
        body = HostResponse.from_orm(self.host)
        self.assertEqual((body.domain, body.ip), (None, None))
        self.assertEqual(body.link_address, self.host.link_address)

    def test_the_endpoint_explains_why_the_password_is_needed(self):
        # modify_host is also the name of the zone endpoint, so go through the routes
        endpoint = next(
            r.endpoint for r in router.host_router.routes if "PUT" in r.methods
        )
        with self.assertRaises(HTTPException) as raised:
            endpoint(self.host.id, self.modify(port=2054), None, db=self.db, admin=None)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(
            raised.exception.detail,
            PASSWORD_REQUIRED,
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

    def test_active_accounts_of_a_zone(self):
        Base.metadata.create_all(self.db.get_bind(), tables=[Account.__table__])
        zone_id = self.host.host_zone_id
        zones = ((zone_id, True), (zone_id, True), (zone_id, False))
        self.db.add_all(
            Account(
                user_id=1,
                email=f"a{n}",
                uuid=str(uuid4()),
                host_zone_id=zone,
                enable=on,
            )
            for n, (zone, on) in enumerate((*zones, (self.other_zone.id, True)))
        )
        self.db.commit()
        body = router.get_active_accounts(zone_id, db=self.db, admin=None)
        self.assertEqual(body, {"total": 2})
        with self.assertRaises(HTTPException) as raised:
            router.get_active_accounts(99, db=self.db, admin=None)
        self.assertEqual(raised.exception.status_code, 404)

    def test_search_by_port_works_on_postgresql(self):
        # PostgreSQL has no ILIKE for an integer column; SQLite accepts it
        self.assertEqual(get_hosts(self.db, q="2053")[1], 1)
        sql = str(host_search("2053").compile(dialect=postgresql.dialect()))
        self.assertIn("CAST(host.port AS VARCHAR)", sql)


class EngineTest(unittest.TestCase):
    def test_a_failed_statement_does_not_show_its_values(self):
        # a second engine from the same file; the real one may be a real database
        with patch("src.db_config.SQLALCHEMY_DATABASE_URL", "sqlite://"):
            engine = runpy.run_path(database.__file__)["engine"]
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            with self.assertRaises(DBAPIError) as raised:
                connection.execute(
                    text("INSERT INTO missing VALUES (:password)"),
                    {"password": "s3cret"},
                )
        self.assertIn("INSERT INTO missing", str(raised.exception))
        self.assertNotIn("s3cret", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
