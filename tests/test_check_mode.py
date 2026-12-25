"""Starts the real app in its own process: bots and jobs attach on import."""

import json
import os
import subprocess
import sys
import unittest

START = """
import asyncio, json
from unittest.mock import patch
from telebot import TeleBot, apihelper

with patch.object(TeleBot, "infinity_polling") as polling, patch.object(
    apihelper, "_make_request", return_value=True
) as request:
    import src
    from src.admins.models import AdminAccount, AdminAuditLog

    tables = [AdminAccount.__table__, AdminAuditLog.__table__]
    src.Base.metadata.create_all(src.engine, tables=tables)
    asyncio.run(src.app.router.startup())
    running = src.scheduler.running
    asyncio.run(src.app.router.shutdown())
print(json.dumps([running, polling.call_count, request.call_count > 0]))
"""


def start_app(check_mode: str) -> list:
    env = {
        **os.environ,
        "ELORA_CHECK_MODE": check_mode,
        "DEBUG": "true",
        "SQLALCHEMY_DATABASE_URL": "sqlite://",
        "TELEGRAM_API_TOKEN": "1:fake",
        "TELEGRAM_PAYMENT_API_TOKEN": "2:fake",
        "PYTHONIOENCODING": "utf-8",
    }
    done = subprocess.run(
        [sys.executable, "-c", START],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        timeout=60,
    )
    if done.returncode:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout.splitlines()[-1])


class CheckModeTest(unittest.TestCase):
    def test_no_jobs_no_polling_no_telegram_requests(self):
        self.assertEqual(start_app("1"), [False, 0, False])

    def test_a_normal_start_runs_jobs_and_both_bots(self):
        self.assertEqual(start_app("0"), [True, 2, True])


if __name__ == "__main__":
    unittest.main()
