import glob
import importlib.util
import os
import unittest

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

VERSIONS = os.path.join(
    os.path.dirname(__file__), "..", "src", "migration", "alembic", "versions"
)


def load(pattern):
    (path,) = glob.glob(os.path.join(VERSIONS, pattern))
    spec = importlib.util.spec_from_file_location(pattern.strip("*.py"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UnseedReferralSettingsTest(unittest.TestCase):
    def test_removes_only_untouched_seeds(self):
        seeds = load("3bb3af4670ca_*.py").SETTING_SEEDS
        unseed = load("*_unseed_referral_settings.py")
        self.assertEqual(unseed.down_revision, "3bb3af4670ca")

        engine = sa.create_engine("sqlite://")
        with engine.begin() as conn:
            conn.execute(
                sa.text("CREATE TABLE config_settings (key VARCHAR, value VARCHAR)")
            )
            insert = sa.text("INSERT INTO config_settings VALUES (:key, :value)")
            for key, value, _ in seeds:
                if key == "REFERRAL_ORDER_SCORE_PERCENT":
                    value = "10"  # edited by an admin
                conn.execute(insert, {"key": key, "value": value})
            conn.execute(insert, {"key": "OTHER", "value": "5"})

            with Operations.context(MigrationContext.configure(conn)):
                unseed.upgrade()

            rows = conn.execute(sa.text("SELECT key, value FROM config_settings"))
            self.assertEqual(
                sorted(rows.fetchall()),
                [("OTHER", "5"), ("REFERRAL_ORDER_SCORE_PERCENT", "10")],
            )


if __name__ == "__main__":
    unittest.main()
