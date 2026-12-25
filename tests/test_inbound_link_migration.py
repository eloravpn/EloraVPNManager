"""The links are filled from the old configs without losing or changing a value.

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
# the names that the old columns can hold
security = sa.Enum("default", "none", "reality", name="inboundsecurity")
protocol = sa.Enum("default", "VMess", "Trojan", "Shadowsocks", name="inboundtype")
finger_print = sa.Enum("default", "chrome", "firefox", name="inboundfingerprint")
NETWORKS = ("ws", "tcp", "grpc", "kcp", "http", "httpupgrade", "splithttp")
network = sa.Enum(*NETWORKS, name="inboundnetwork")

host_zone = sa.Table("host_zone", old, sa.Column("id", sa.Integer, primary_key=True))
host = sa.Table(
    "host",
    old,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("host_zone_id", sa.ForeignKey("host_zone.id"), nullable=False),
)
inbound = sa.Table(
    "inbound",
    old,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("host_id", sa.ForeignKey("host.id")),
    sa.Column("security", security, nullable=False),
    sa.Column("type", protocol, nullable=False),
)
inbound_config = sa.Table(
    "inbound_config",
    old,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("inbound_id", sa.ForeignKey("inbound.id")),
    sa.Column("remark", sa.String(128)),
    sa.Column("port", sa.Integer),
    sa.Column("domain", sa.String(128)),
    sa.Column("host", sa.String(128)),
    sa.Column("sni", sa.String(128)),
    sa.Column("address", sa.String(128)),
    sa.Column("path", sa.String(400)),
    sa.Column("pbk", sa.String(400)),
    sa.Column("sid", sa.String(400)),
    sa.Column("spx", sa.String(400)),
    sa.Column("enable", sa.Boolean),
    sa.Column("develop", sa.Boolean),
    sa.Column("finger_print", finger_print, nullable=False),
    sa.Column("security", security, nullable=False),
    sa.Column("network", network, nullable=False),
    sa.Column("alpn", sa.String(400)),
    sa.Column("type", protocol, nullable=False),
    sa.Column("created_at", sa.DateTime),
    sa.Column("modified_at", sa.DateTime),
)

VALUES = {
    "security": {"default": "tls", "none": "none", "reality": "reality"},
    "finger_print": {"default": "none", "chrome": "chrome", "firefox": "firefox"},
    "type": {
        "default": "vless",
        "VMess": "vmess",
        "Trojan": "trojan",
        "Shadowsocks": "shadowsocks",
    },
    "network": {name: name for name in NETWORKS},
}
TEXTS = "remark domain host sni address path pbk sid spx alpn".split()
NULLABLE = TEXTS + "port enable develop created_at modified_at".split()


def config(id, inbound_id=1, **changes):
    row = {name: f"{name} {id} ü" for name in TEXTS}
    row.update(
        id=id,
        inbound_id=inbound_id,
        port=id,
        alpn='["h2", "http/1.1"]',
        enable=True,
        develop=False,
        finger_print="default",
        security="default",
        network="ws",
        type="default",
        created_at=datetime(2024, 1, 2, 3, 4, 5, 678901),
        modified_at=datetime(2025, 6, 7, 8, 9, 10, 111213),
    )
    row.update(changes)
    return row


# the ids do not follow the order of insertion
CONFIGS = [
    config(900 - n, inbound_id=1 + n % 2, **{column: name})
    for n, (column, name) in enumerate(
        (column, name) for column, names in VALUES.items() for name in names
    )
] + [
    config(50, enable=False, develop=True),
    config(40, **dict.fromkeys(NULLABLE)),
    config(60, **dict.fromkeys(TEXTS, "")),
    config(30, inbound_id=None),
    config(990, inbound_id=None),
]


def load_revision():
    (path,) = glob.glob(os.path.join(VERSIONS, "*_add_inbound_links.py"))
    spec = importlib.util.spec_from_file_location("add_inbound_links", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InboundLinkMigrationTest(unittest.TestCase):
    def setUp(self):
        engine = sa.create_engine(os.environ.get("MIGRATION_TEST_URL", "sqlite://"))
        self.addCleanup(engine.dispose)
        self.conn = engine.connect()
        self.addCleanup(self.conn.close)  # rolls back, the enum types too

    def upgrade(self):
        old.create_all(self.conn, checkfirst=False)
        self.conn.execute(host_zone.insert(), {"id": 1})
        self.conn.execute(host.insert(), {"id": 1, "host_zone_id": 1})
        for id in (1, 2):
            self.conn.execute(
                inbound.insert(),
                {"id": id, "host_id": 1, "security": "default", "type": "default"},
            )
        self.conn.execute(inbound_config.insert(), CONFIGS)
        self.revision = load_revision()
        with Operations.context(MigrationContext.configure(self.conn)):
            with self.assertLogs("alembic", "INFO") as logs:
                self.revision.upgrade()
        self.log = logs.output

    def links(self):
        table = sa.Table("inbound_link", sa.MetaData(), autoload_with=self.conn)
        rows = self.conn.execute(table.select().order_by(table.c.id))
        return [dict(row) for row in rows.mappings()]

    def test_every_value_is_copied(self):
        self.upgrade()
        expected = []
        for row in sorted(CONFIGS, key=lambda row: row["id"]):
            if row["inbound_id"] is None:
                continue
            link = dict(row, pinned=True)
            for column, values in VALUES.items():
                link[column] = values[row[column]]
            del link["id"]
            expected.append(link)

        links = self.links()
        ids = [link.pop("id") for link in links]
        self.assertEqual(links, expected)
        self.assertEqual(ids, sorted(set(ids)))
        self.assertEqual(len(self.log), 1)
        self.assertIn("2 inbound configs without an inbound", self.log[0])

    def test_the_old_configs_stay_as_they_are(self):
        self.upgrade()
        rows = self.conn.execute(inbound_config.select()).mappings()
        self.assertEqual(
            sorted(map(dict, rows), key=lambda row: row["id"]),
            sorted(CONFIGS, key=lambda row: row["id"]),
        )

    def test_deleting_an_inbound_deletes_its_links(self):
        if self.conn.dialect.name == "sqlite":
            self.conn.execute(sa.text("PRAGMA foreign_keys=ON"))
        self.upgrade()
        self.assertEqual({link["inbound_id"] for link in self.links()}, {1, 2})
        self.conn.execute(sa.text("DELETE FROM inbound_config WHERE inbound_id = 1"))
        self.conn.execute(sa.text("DELETE FROM inbound WHERE id = 1"))
        self.assertEqual({link["inbound_id"] for link in self.links()}, {2})

    def test_going_back_removes_only_what_was_added(self):
        self.upgrade()
        with Operations.context(MigrationContext.configure(self.conn)):
            self.revision.downgrade()
        inspector = sa.inspect(self.conn)
        self.assertEqual(set(inspector.get_table_names()), set(old.tables))
        for name, table in old.tables.items():
            columns = [column["name"] for column in inspector.get_columns(name)]
            self.assertEqual(columns, table.columns.keys())


if __name__ == "__main__":
    unittest.main()
