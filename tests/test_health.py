import json
import os
import unittest
from unittest.mock import MagicMock

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.logger import logger
from src.system.health import is_healthy
from src.system.router import get_health


class HealthTest(unittest.TestCase):
    def setUp(self):
        self.head = ScriptDirectory.from_config(
            Config("alembic.ini")
        ).get_current_head()
        self.db = Session(create_engine("sqlite://"))
        self.addCleanup(self.db.close)

    def database_at(self, revision):
        self.db.execute(text("CREATE TABLE alembic_version (version_num VARCHAR)"))
        self.db.execute(
            text("INSERT INTO alembic_version VALUES (:r)"), {"r": revision}
        )

    def test_ok_when_the_database_matches_the_code(self):
        self.database_at(self.head)
        self.assertTrue(is_healthy(self.db))
        response = get_health(self.db)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.body), {"status": "ok"})

    def test_works_from_another_folder(self):
        self.database_at(self.head)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(os.path.dirname(__file__))
        self.assertTrue(is_healthy(self.db))

    def test_error_when_a_migration_is_missing(self):
        self.database_at("0123456789ab")
        response = get_health(self.db)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.body), {"status": "error"})

    def test_error_when_the_database_was_never_migrated(self):
        self.assertFalse(is_healthy(self.db))

    def test_a_database_error_is_not_shown(self):
        db = MagicMock()
        db.execute.side_effect = OperationalError(
            "SELECT", {}, Exception("secret-host")
        )
        with self.assertLogs(logger, "ERROR") as logs:
            response = get_health(db)
        # anyone can call this, so a failure is one short line
        self.assertEqual(len(logs.output[0].splitlines()), 1)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.body), {"status": "error"})


if __name__ == "__main__":
    unittest.main()
