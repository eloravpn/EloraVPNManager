"""The fingerprint the owner compares before and after link building changes."""

import io
import re
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from scripts.subscription_fingerprint import fingerprint, main
from src.accounts.models import Account
from src.database import Base
from src.hosts.models import Host, HostZone
from src.inbound_configs.models import InboundConfig
from src.inbounds.models import Inbound
from src.inbounds.schemas import InboundNetwork, InboundSecurity, InboundType

FIRST = "11111111-1111-4111-8111-111111111111"
SECOND = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"


def option(lines, zone, name):
    return next(x for x in lines if x.startswith(f"zone={zone} option={name} "))


class FingerprintTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        models = (HostZone, Host, Inbound, InboundConfig, Account)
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
            self.add_config(zone, f"node {zone}", f"n{zone}.example.com")
            for n, uuid in enumerate(uuids):
                self.db.add(
                    Account(
                        host_zone_id=zone, uuid=uuid, email=f"a{zone}{n}@example.com"
                    )
                )
        self.db.commit()

    def add_config(self, inbound_id, remark, address, develop=False):
        config = InboundConfig(
            inbound_id=inbound_id,
            remark=remark,
            address=address,
            port=443,
            host="",
            sni="",
            path="/ws",
            enable=True,
            develop=develop,
            security=InboundSecurity.tls,
            network=InboundNetwork.ws,
            type=InboundType.VLESS,
        )
        self.db.add(config)
        self.db.commit()
        return config

    def config_of(self, zone):
        return self.db.query(InboundConfig).filter_by(inbound_id=zone).one()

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
        self.config_of(1).path = "/other"
        self.db.commit()
        changed = set(before) - set(fingerprint(self.db))
        self.assertEqual(changed, {x for x in before if x.startswith("zone=1 ")})

    def test_a_changed_address_shows_where_the_address_is_not_replaced(self):
        before = fingerprint(self.db)
        self.config_of(1).address = "new.example.com"
        self.db.commit()
        after = fingerprint(self.db)
        self.assertNotEqual(option(before, 1, "plain"), option(after, 1, "plain"))
        self.assertEqual(option(before, 1, "address"), option(after, 1, "address"))

    def test_any_account_of_the_zone_gives_the_same_hash(self):
        before = fingerprint(self.db)
        self.db.query(Account).filter_by(uuid=FIRST).delete()
        self.db.commit()
        self.assertEqual(before, fingerprint(self.db))

    def test_a_test_only_config_changes_develop_only(self):
        before = fingerprint(self.db, ["node"])
        self.add_config(1, "node test", "t.example.com", develop=True)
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

    def test_a_broken_zone_is_reported_without_its_values(self):
        self.config_of(1).alpn = "n1.example.com{"
        self.db.commit()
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
        self.config_of(1).alpn = "{"
        self.db.commit()
        with self.assertRaises(SystemExit) as stopped:
            self.run_main()
        self.assertIn("do not compare", str(stopped.exception.code))

    def test_the_command_fails_when_there_is_nothing_to_compare(self):
        self.db.query(HostZone).delete()
        self.db.commit()
        with self.assertRaises(SystemExit) as stopped:
            self.run_main()
        self.assertIn("No host zone", str(stopped.exception.code))

    def test_the_command_does_not_print_a_database_error(self):
        InboundConfig.__table__.drop(self.engine)
        HostZone.__table__.drop(self.engine)
        with self.assertRaises(SystemExit) as stopped:
            self.run_main()
        self.assertEqual(stopped.exception.code, "Failed: OperationalError")


if __name__ == "__main__":
    unittest.main()
