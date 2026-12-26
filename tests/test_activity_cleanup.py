import asyncio
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from src import jobs  # noqa: F401  the app loads the jobs
from src.activity.models import ActivityLog
from src.activity.router import activity_router
from src.activity.settings import SETTING_KEYS, load_settings
from src.admins.schemas import Admin
from src.config_setting.models import ConfigSetting
from src.config_setting.router import list_configs
from src.config_setting.service import delete_setting, set_setting
from src.jobs import activity_jobs
from tests.admin_db import ADMIN_TABLES
from tests.asgi import make_app, request
from tests.referral_db import make_engine

NOW = datetime(2026, 12, 25, 0, 0)


class SettingsCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(extra_tables=ADMIN_TABLES)
        self.make_session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.make_session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def store(self, key, value, value_type="str"):
        self.db.add(ConfigSetting(key=key, value=value, value_type=value_type))
        self.db.commit()

    def entries(self, action=None):
        query = self.db.query(ActivityLog).order_by(ActivityLog.id)
        return query.filter_by(action=action).all() if action else query.all()


class RetentionSettingsTest(SettingsCase):
    def setUp(self):
        super().setUp()
        self.app = make_app(activity_router, self.db)

    def put(self, bot_days, event_days=730):
        return request(
            self.app,
            "PUT",
            "/api/activity/settings",
            body={"bot_days": bot_days, "event_days": event_days},
        )[0]

    def get(self):
        return request(self.app, "GET", "/api/activity/settings")[1]

    def test_defaults(self):
        self.assertEqual(self.get(), {"bot_days": 90, "event_days": 730})

    def test_a_period_that_is_not_sent_stays(self):
        self.put(0, 0)
        url = "/api/activity/settings"
        self.assertEqual(request(self.app, "PUT", url, body={"bot_days": 30})[0], 200)
        self.assertEqual(self.get(), {"bot_days": 30, "event_days": 0})

    def test_allowed_and_refused_values(self):
        for value in (0, 7, 3650):
            self.assertEqual(self.put(value), 200)
            self.assertEqual(self.get()["bot_days"], value)
        for value in (-1, 1, 6, 3651, "abc", True, 7.5, None):
            with self.subTest(value):
                self.assertEqual(self.put(value), 422)
                self.assertEqual(self.put(90, value), 422)
        self.assertEqual(self.get()["bot_days"], 3650)

    def test_needs_a_signed_in_admin(self):
        app = make_app(activity_router, self.db, signed_in=False)
        for method in ("GET", "PUT"):
            self.assertEqual(request(app, method, "/api/activity/settings")[0], 401)

    def test_keys_are_not_in_the_general_list(self):
        self.put(30)
        rows = asyncio.run(list_configs(db=self.db, admin=Admin(username="a")))
        self.assertEqual(rows, [])

    def test_bad_stored_values_use_the_default(self):
        key = SETTING_KEYS["bot_days"]
        for value in ("abc", "-5", "3", "7.5", "True"):
            with self.subTest(value):
                self.store(key, value)
                with self.assertLogs("uvicorn.default", "WARNING"):
                    self.assertEqual(load_settings(self.db).bot_days, 90)
                self.db.query(ConfigSetting).delete()
        self.store(key, "9999")
        self.assertEqual(load_settings(self.db).bot_days, 3650)


class SettingEntriesTest(SettingsCase):
    def test_a_change_names_the_key_and_not_the_value(self):
        set_setting(self.db, "SOME_TOKEN", "secret-1")
        set_setting(self.db, "SOME_TOKEN", "secret-1")
        set_setting(self.db, "SOME_TOKEN", "secret-2")
        delete_setting(self.db, "SOME_TOKEN")
        delete_setting(self.db, "SOME_TOKEN")
        rows = self.entries("settings.edited")
        self.assertEqual([r.details["key"] for r in rows], ["SOME_TOKEN"] * 3)
        for row in rows:
            self.assertNotIn("secret", row.summary + json.dumps(row.details))


class CleanupTest(SettingsCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(activity_jobs, "GetDB", self.make_session)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, kind, age, count=1):
        action = {"bot": "bot.menu", "event": "order.paid"}[kind]
        row = dict(
            kind=kind,
            action=action,
            created_at=NOW - age,
            actor_type="system",
            result="ok",
            summary=f"{kind} {age}",
            search_text="",
        )
        self.db.bulk_insert_mappings(ActivityLog, [dict(row) for _ in range(count)])
        self.db.commit()

    def left(self):
        self.db.expire_all()
        return [r.summary for r in self.entries() if r.action != "log.cleaned"]

    def test_each_kind_has_its_own_period(self):
        for kind, days in (("bot", 91), ("bot", 89), ("event", 731), ("event", 91)):
            self.add(kind, timedelta(days=days))
        activity_jobs.clean_activity_log(NOW)
        self.assertEqual(
            self.left(), ["bot 89 days, 0:00:00", "event 91 days, 0:00:00"]
        )

    def test_zero_keeps_everything(self):
        for key in SETTING_KEYS.values():
            self.store(key, "0", "int")
        self.add("bot", timedelta(days=5000))
        self.add("event", timedelta(days=5000))
        activity_jobs.clean_activity_log(NOW)
        self.assertEqual(len(self.left()), 2)
        self.assertEqual(self.entries("log.cleaned"), [])

    def test_nothing_younger_than_seven_days_goes(self):
        self.store(SETTING_KEYS["bot_days"], "7", "int")
        self.store(SETTING_KEYS["event_days"], "1", "int")
        self.add("bot", timedelta(days=6, hours=23))
        self.add("event", timedelta(days=6, hours=23))
        activity_jobs.clean_activity_log(NOW)
        self.assertEqual(len(self.left()), 2)

    def test_batches(self):
        self.add("bot", timedelta(days=100), 12_000)
        commits = []
        event.listen(self.engine, "commit", lambda connection: commits.append(1))
        activity_jobs.clean_activity_log(NOW)
        self.assertEqual(self.left(), [])
        row = self.entries("log.cleaned")[0]
        self.assertEqual(row.details, {"bot": 12000, "event": 0})
        self.assertEqual(row.actor_name, "activity cleanup")
        # three batches, one look at the other kind, and the entry
        self.assertEqual(len(commits), 5)

    def test_an_error_stays_in_the_job(self):
        with patch.object(activity_jobs, "load_settings", side_effect=ValueError("x")):
            with self.assertLogs("uvicorn.default", "ERROR"):
                activity_jobs.clean_activity_log(NOW)


if __name__ == "__main__":
    unittest.main()
