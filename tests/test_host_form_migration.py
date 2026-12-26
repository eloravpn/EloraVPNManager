"""An empty host domain is filled from the ip, and nothing else changes.

CI runs this on PostgreSQL too, with MIGRATION_TEST_URL. Nothing is committed.
"""

import glob
import importlib.util
import os
import unittest
from datetime import datetime

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

VERSIONS = os.path.join(
    os.path.dirname(__file__), "..", "src", "migration", "alembic", "versions"
)

old = sa.MetaData()
host = sa.Table(
    "host",
    old,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("domain", sa.String(128), unique=True),
    sa.Column("ip", sa.String(128), unique=True),
    sa.Column("modified_at", sa.DateTime),
)
inbound = sa.Table("inbound", old, sa.Column("id", sa.Integer, primary_key=True))

HOSTS = [  # id, domain, ip, domain after
    (1, None, "192.0.2.1", "192.0.2.1"),
    (2, "", "192.0.2.2", "192.0.2.2"),
    (3, "panel.example.com", "192.0.2.3", "panel.example.com"),
    (4, "192.0.2.5", "192.0.2.4", "192.0.2.5"),
    (5, None, "192.0.2.5", None),  # host 4 has that domain
    (6, None, None, None),
    (7, None, "", None),
]


MODIFIED = datetime(2025, 6, 7, 8, 9, 10, 111213)


class HostFormMigrationTest(unittest.TestCase):
    def setUp(self):
        engine = sa.create_engine(os.environ.get("MIGRATION_TEST_URL", "sqlite://"))
        self.addCleanup(engine.dispose)
        self.conn = engine.connect()
        self.addCleanup(self.conn.close)  # rolls back
        old.create_all(self.conn, checkfirst=False)
        self.conn.execute(
            host.insert(),
            [
                dict(id=i, domain=d, ip=ip, modified_at=MODIFIED)
                for i, d, ip, _ in HOSTS
            ],
        )
        (path,) = glob.glob(os.path.join(VERSIONS, "*_add_host_form_columns.py"))
        spec = importlib.util.spec_from_file_location("host_form_columns", path)
        self.revision = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.revision)

    def run_revision(self, step):
        with Operations.context(MigrationContext.configure(self.conn)):
            getattr(self.revision, step)()

    def columns(self, table):
        return {c["name"] for c in sa.inspect(self.conn).get_columns(table)}

    def domains(self):
        rows = self.conn.execute(sa.select(host.c.domain).order_by(host.c.id))
        return list(rows.scalars())

    def test_up_and_down(self):
        self.run_revision("upgrade")
        self.assertEqual(self.columns("host"), {*host.columns.keys(), "link_address"})
        modified = self.conn.execute(sa.select(host.c.modified_at)).scalars()
        self.assertEqual(set(modified), {MODIFIED})
        self.assertEqual(
            self.columns("inbound"), {"id", "accounts_off", "flow_pending"}
        )
        self.assertEqual(self.domains(), [after for *_, after in HOSTS])
        self.run_revision("downgrade")
        for name, table in old.tables.items():
            self.assertEqual(self.columns(name), set(table.columns.keys()))
        self.assertEqual(self.domains(), [after for *_, after in HOSTS])


if __name__ == "__main__":
    unittest.main()
