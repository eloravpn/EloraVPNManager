"""Changes the app in /app, for update_test.sh and migrate_test.sh. Usage: change.py <kind>"""

import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

MIGRATION = '''"""test"""
from alembic import op

revision = "{revision}"
down_revision = "{head}"
branch_labels = None
depends_on = None


def upgrade():
    with op.get_context().autocommit_block():
        op.execute("""{sql}""")
    {last}


def downgrade():
    pass
'''
# committed before the update fails, so only a restored backup brings it back
DAMAGE = 'UPDATE "user" SET balance = 0'


def add_migration(revision: str, sql: str, last: str = "pass") -> None:
    config = Config("/app/alembic.ini")
    config.set_main_option("script_location", "/app/src/migration/alembic")
    head = ScriptDirectory.from_config(config).get_current_head()
    text = MIGRATION.format(revision=revision, head=head, sql=sql, last=last)
    Path(f"/app/src/migration/alembic/versions/{revision}_test.py").write_text(text)


def change_health(line: str) -> None:
    with open("/app/src/system/health.py", "a") as file:
        file.write(f"\n\n{line}\n")


kind = sys.argv[1]
if kind == "slow-migration":
    add_migration("7e5700000001", "SELECT pg_sleep(10)")
elif kind == "broken-migration":
    add_migration("7e5700000002", DAMAGE, 'raise RuntimeError("broken on purpose")')
elif kind == "loses-balances":
    add_migration("7e5700000004", DAMAGE)
elif kind == "never-healthy":
    add_migration("7e5700000003", DAMAGE)
    change_health("is_healthy = lambda db: False")
elif kind == "broken-postgres":
    compose = Path("/app/server-files/compose.yaml")
    line = "    shm_size: 128mb\n"
    text = compose.read_text()
    assert text.count(line) == 1
    broken = '    command: [postgres, -c, "no_such_setting=1"]\n'
    compose.write_text(text.replace(line, line + broken))
elif kind == "fails-when-open":
    change_health(
        "from src.config import CHECK_MODE\n\nis_healthy = lambda db: CHECK_MODE"
    )
elif kind != "same":
    sys.exit(f"unknown kind {kind}")
