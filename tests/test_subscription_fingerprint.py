"""The fingerprint the owner compares before and after link building changes."""

import io
import logging
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from scripts.subscription_fingerprint import fingerprint, main
from src.accounts.models import Account
from src.database import Base
from src.hosts.models import Host, HostZone
from src.inbounds.models import Inbound, InboundLink
from src.inbounds.schemas import InboundType
from src.subscription import router

FIRST = "11111111-1111-4111-8111-111111111111"
SECOND = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"
# made up: a mistyped database URL, whose text SQLAlchemy quotes in its error
BAD_URL = "postgresql//bob:S3CRETPW@db.example.com/elora"
SECRETS = ("S3CRETPW", "db.example.com", "postgresql//")


def option(lines, zone, name):
    return next(x for x in lines if x.startswith(f"zone={zone} option={name} "))


class FingerprintTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        models = (HostZone, Host, Inbound, InboundLink, Account)
        Base.metadata.create_all(self.engine, tables=[m.__table__ for m in models])
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()
        self.addCleanup(self.db.close)
        for zone, uuids in ((1, (FIRST, SECOND)), (2, (OTHER,))):
            self.db.add(HostZone(id=zone, name=f"zone {zone}"))
            self.db.add(Host(id=zone, host_zone_id=zone, enable=True))
            self.db.add(
                Inbound(
                    id=zone,
                    host_id=zone,
                    key=1,
                    enable=True,
                    type=InboundType.VLESS,
                )
            )
            self.add_link(zone, f"node {zone}", f"n{zone}.example.com")
            for n, uuid in enumerate(uuids):
                self.db.add(
                    Account(
                        host_zone_id=zone, uuid=uuid, email=f"a{zone}{n}@example.com"
                    )
                )
        self.db.commit()

    def add_link(self, inbound_id, remark, address, develop=False):
        link = InboundLink(
            inbound_id=inbound_id,
            remark=remark,
            address=address,
            port=443,
            host="",
            sni="",
            path="/ws",
            enable=True,
            develop=develop,
            finger_print="none",
            security="tls",
            network="ws",
            type="vless",
        )
        self.db.add(link)
        self.db.commit()
        return link

    def link_of(self, zone):
        return self.db.query(InboundLink).filter_by(inbound_id=zone).one()

    def test_the_same_data_gives_the_same_lines(self):
        lines = fingerprint(self.db, ["node"])
        self.assertEqual(lines, fingerprint(self.db, ["node"]))
        self.assertEqual(
            [line.split(" lines=")[0] for line in lines],
            [
                f"zone={zone} option={name}"
                for zone in (1, 2)
                for name in ("plain", "develop", "address", "q=1")
            ],
        )
        for line in lines:
            self.assertRegex(line, r" lines=1 sha256=[0-9a-f]{64}$")

    def test_a_changed_path_changes_its_zone_only(self):
        before = fingerprint(self.db)
        self.link_of(1).path = "/other"
        self.db.commit()
        changed = set(before) - set(fingerprint(self.db))
        self.assertEqual(changed, {x for x in before if x.startswith("zone=1 ")})

    def test_a_changed_address_shows_where_the_address_is_not_replaced(self):
        before = fingerprint(self.db)
        self.link_of(1).address = "new.example.com"
        self.db.commit()
        after = fingerprint(self.db)
        self.assertNotEqual(option(before, 1, "plain"), option(after, 1, "plain"))
        self.assertEqual(option(before, 1, "address"), option(after, 1, "address"))

    def test_any_account_of_the_zone_gives_the_same_hash(self):
        before = fingerprint(self.db)
        self.db.query(Account).filter_by(uuid=FIRST).delete()
        self.db.commit()
        self.assertEqual(before, fingerprint(self.db))

    def test_a_test_only_link_changes_develop_only(self):
        before = fingerprint(self.db, ["node"])
        self.add_link(1, "node test", "t.example.com", develop=True)
        changed = set(before) - set(fingerprint(self.db, ["node"]))
        self.assertEqual(changed, {option(before, 1, "develop")})

    def test_the_output_has_no_uuid_address_name_or_query(self):
        text = "\n".join(fingerprint(self.db, ["n1.example"]))
        for secret in (FIRST, OTHER, "example", "192.0.2.1", "node", "vless"):
            self.assertNotIn(secret, text)

    def test_a_zone_without_accounts_says_so(self):
        self.db.add(HostZone(id=3, name="empty"))
        self.db.commit()
        self.assertEqual(fingerprint(self.db)[-1], "zone=3 no account")

    def break_zone(self, broken):
        """Reading the links of this zone fails."""
        read = router.get_links_of_zone

        def links(db, host_zone_id, q=None):
            if host_zone_id == broken:
                raise ValueError("n1.example.com")
            return read(db=db, host_zone_id=host_zone_id, q=q)

        patcher = patch.object(router, "get_links_of_zone", links)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_broken_link_is_one_line_less(self):
        self.link_of(1).alpn = "{"
        self.db.commit()
        self.assertIn(" lines=0 ", fingerprint(self.db)[0])

    def test_a_broken_zone_is_reported_without_its_values(self):
        self.break_zone(1)
        lines = fingerprint(self.db)
        self.assertEqual(
            lines[:3],
            [
                f"zone=1 option={name} error=ValueError"
                for name in ("plain", "develop", "address")
            ],
        )
        self.assertTrue(all(" sha256=" in line for line in lines[3:]))

    def test_it_only_reads(self):
        statements = []
        event.listen(
            self.engine,
            "before_cursor_execute",
            lambda conn, cursor, statement, *rest: statements.append(statement),
        )
        fingerprint(self.db, ["node"])
        self.assertTrue(statements)
        for statement in statements:
            self.assertTrue(statement.lstrip().startswith("SELECT"), statement)

    def run_main(self):
        out = io.StringIO()
        with patch("src.database.SessionLocal", self.Session), redirect_stdout(out):
            main([])
        return out.getvalue()

    def test_the_command_prints_the_lines(self):
        self.assertEqual(self.run_main().splitlines(), fingerprint(self.db))

    def test_the_command_fails_when_an_answer_failed(self):
        self.break_zone(1)
        with self.assertRaises(SystemExit) as stopped:
            self.run_main()
        self.assertIn("do not compare", str(stopped.exception.code))

    def test_the_command_fails_when_there_is_nothing_to_compare(self):
        self.db.query(HostZone).delete()
        self.db.commit()
        with self.assertRaises(SystemExit) as stopped:
            self.run_main()
        self.assertIn("Nothing was hashed", str(stopped.exception.code))

    def test_the_command_fails_when_no_zone_has_an_account(self):
        self.db.query(Account).delete()
        self.db.commit()
        out = io.StringIO()
        with patch("src.database.SessionLocal", self.Session), redirect_stdout(out):
            with self.assertRaises(SystemExit) as stopped:
                main([])
        self.assertIn("Nothing was hashed", str(stopped.exception.code))
        self.assertEqual(
            out.getvalue().splitlines(), ["zone=1 no account", "zone=2 no account"]
        )

    def test_the_command_reads_in_read_only_transactions(self):
        self.break_zone(1)  # a failed answer ends the transaction
        options = []
        event.listen(
            self.engine,
            "before_cursor_execute",
            lambda conn, *rest: options.append(conn.get_execution_options()),
        )
        with self.assertRaises(SystemExit):
            self.run_main()
        self.assertTrue(options)
        for used in options:
            self.assertTrue(used.get("postgresql_readonly"), used)

    def test_a_failure_to_open_or_close_the_session_prints_no_address(self):
        for step in ("open", "close"):
            with self.subTest(step):
                error = ValueError(f"cannot reach {BAD_URL}")
                out = io.StringIO()
                with patch("src.database.SessionLocal") as factory:
                    if step == "open":
                        factory.side_effect = error
                    else:
                        factory.return_value.close.side_effect = error
                    with redirect_stdout(out), self.assertRaises(SystemExit) as stopped:
                        main([])
                self.assertEqual(stopped.exception.code, "Failed: ValueError")
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(logging.root.manager.disable, logging.NOTSET)

    def test_a_mistyped_database_url_is_not_printed(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        run = subprocess.run(
            [sys.executable, "scripts/subscription_fingerprint.py"],
            cwd=root,
            env=dict(os.environ, SQLALCHEMY_DATABASE_URL=BAD_URL, DEBUG="true"),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
        )
        self.assertEqual(run.returncode, 1)
        self.assertIn("Failed: ArgumentError", run.stderr)
        for secret in SECRETS:
            self.assertNotIn(secret, run.stdout + run.stderr)

    def test_the_command_does_not_print_a_database_error(self):
        InboundLink.__table__.drop(self.engine)
        HostZone.__table__.drop(self.engine)
        with self.assertRaises(SystemExit) as stopped:
            self.run_main()
        self.assertEqual(stopped.exception.code, "Failed: OperationalError")


if __name__ == "__main__":
    unittest.main()
