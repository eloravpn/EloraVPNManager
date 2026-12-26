import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from src import config
from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode
from src.admins.passwords import check_password, hash_password
from src.admins.reset_owner import reset_owner
from tests.admin_db import make_admin, make_session

# The real command, with both bots built. Nothing may be sent, polled or started.
START = """
import runpy, sys

def forbid(name):
    def called(*args, **kwargs):
        print("CALLED", name, file=sys.stderr)
        raise RuntimeError(name)
    return called

import uvicorn
from apscheduler.schedulers.background import BackgroundScheduler
from telebot import TeleBot, apihelper

apihelper._make_request = forbid("_make_request")
TeleBot.infinity_polling = forbid("infinity_polling")
TeleBot.polling = forbid("polling")
uvicorn.run = forbid("uvicorn.run")
BackgroundScheduler.start = forbid("scheduler.start")

from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode
from src.database import Base, engine
tables = [m.__table__ for m in (AdminAccount, AdminAuditLog, AdminLinkCode)]
Base.metadata.create_all(engine, tables=tables)

sys.argv = ["reset_owner", *sys.argv[1:]]
runpy.run_module("src.admins.reset_owner", run_name="__main__")
"""


class ResetOwnerTest(unittest.TestCase):
    def setUp(self):
        self.db = make_session()
        self.addCleanup(self.db.close)

    def reset(self, username, telegram_id=77):
        with patch.object(config, "TELEGRAM_ADMIN_ID", telegram_id):
            password = reset_owner(self.db, username)
        self.db.expire_all()
        return password

    def test_an_existing_admin_becomes_an_owner_who_can_sign_in(self):
        row = make_admin(self.db, "Old Boss", role="admin", enable=False, telegram_id=5)
        row.telegram_username = "old"
        code = AdminLinkCode(
            admin_id=row.id,
            code_hash="a" * 64,
            expires_at=datetime.utcnow() + timedelta(minutes=5),
        )
        self.db.add(code)
        self.db.commit()
        password = self.reset("old boss")
        self.assertTrue(check_password(password, row.hashed_password))
        self.assertEqual(
            (row.role, row.enable, row.must_change_password, row.session_version),
            ("owner", True, True, 2),
        )
        self.assertEqual((row.telegram_id, row.telegram_username), (None, None))
        self.assertIsNotNone(code.used_at)
        log = self.db.query(AdminAuditLog).one()
        self.assertEqual(
            (log.action, log.actor_id, log.target_id),
            ("owner_recovered", None, row.id),
        )
        self.assertNotIn(password, str(log.details))

    def test_a_change_during_the_recovery_does_not_win(self):
        row = make_admin(self.db, "boss")

        def hash_during_another_change(password):
            self.db.query(AdminAccount).filter_by(id=row.id).update(
                {"enable": False, "role": "admin", "telegram_id": 5},
                synchronize_session=False,
            )
            return hash_password(password)

        name = "src.admins.reset_owner.hash_password"
        with patch(name, hash_during_another_change):
            self.reset("boss")
        self.assertEqual((row.role, row.enable, row.telegram_id), ("owner", True, None))

    def test_an_unknown_name_creates_an_owner(self):
        make_admin(self.db, "sara", role="admin")
        password = self.reset("boss")
        row = self.db.query(AdminAccount).filter_by(username="boss").one()
        self.assertTrue(check_password(password, row.hashed_password))
        self.assertEqual((row.role, row.must_change_password), ("owner", True))
        self.assertIsNone(row.telegram_id)
        self.assertEqual(self.db.query(AdminAuditLog).one().target_id, row.id)

    def test_the_first_admin_keeps_the_telegram_id_of_before(self):
        self.reset("boss")
        self.assertEqual(self.db.query(AdminAccount).one().telegram_id, 77)

    def test_a_new_name_must_follow_the_rule(self):
        for name in ("ab", "the boss", "a\0bc"):
            with self.assertRaises(ValueError):
                self.reset(name)
        self.assertEqual(self.db.query(AdminAccount).count(), 0)


class CommandTest(unittest.TestCase):
    def run_command(self, *arguments):
        with tempfile.TemporaryDirectory() as folder:
            env = {
                **os.environ,
                "ELORA_CHECK_MODE": "0",
                "DEBUG": "true",
                "SQLALCHEMY_DATABASE_URL": "sqlite:///"
                + os.path.join(folder, "db.sqlite3"),
                "TELEGRAM_API_TOKEN": "1:fake",
                "TELEGRAM_PAYMENT_API_TOKEN": "2:fake",
                "PYTHONIOENCODING": "utf-8",
            }
            return subprocess.run(
                [sys.executable, "-c", START, *arguments],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                timeout=60,
            )

    def test_prints_the_password_and_starts_nothing(self):
        done = self.run_command("boss")
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertNotIn("CALLED", done.stderr)
        self.assertRegex(done.stdout, r"Username:\s+boss\n")
        self.assertRegex(done.stdout, r"Password:\s+[\w-]{20}\n")
        self.assertEqual(len(done.stdout.splitlines()), 3)

    def test_needs_one_name(self):
        self.assertEqual(self.run_command().returncode, 2)

    def test_a_bad_name_is_explained(self):
        done = self.run_command("a b")
        self.assertEqual(done.returncode, 1)
        self.assertIn("3 to 64 characters", done.stderr)
        self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()
