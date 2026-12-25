import json
import unittest
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.activity.actor import Actor, acting, as_job, current, reset_actor, set_actor
from src.activity.changes import diff, snapshot
from src.activity.models import ActivityLog
from src.activity.service import record, record_now
from src.activity.text import search_words
from src.admins.schemas import Admin
from src.database import Base
from src.users.models import User


class ActivityCase(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(
            self.engine, tables=[User.__table__, ActivityLog.__table__]
        )
        # as in production
        self.db = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )()
        self.db.execute(
            User.__table__.insert().values(
                id=1,
                username="sara",
                first_name="Sara",
                last_name="K",
                telegram_chat_id=111,
                telegram_username="s_x",
            )
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def rows(self):
        return self.db.query(ActivityLog).order_by(ActivityLog.id).all()


class RecordTest(ActivityCase):
    def test_record_joins_the_callers_transaction(self):
        record(
            self.db, "order.paid", user_id=1, order_id=7, amount=-100, summary="Order 7"
        )
        self.db.rollback()
        self.assertEqual(self.rows(), [])

    def test_record_fills_customer_and_actor(self):
        with acting("admin", "boss"):
            record(self.db, "order.paid", user_id=1, summary="Order 7")
        self.db.commit()
        row = self.rows()[0]
        self.assertEqual(
            (row.kind, row.actor_type, row.actor_name, row.user_name, row.telegram_id),
            ("event", "admin", "boss", "Sara K", 111),
        )
        self.assertEqual((row.result, row.details), ("ok", None))
        self.assertIsNotNone(row.created_at)
        for word in ("order", "7", "sara", "s", "x"):
            self.assertIn(word, row.search_text.split())

    def test_customer_is_found_by_telegram_id(self):
        record(self.db, "bot.menu", telegram_id=111, summary="Menu")
        record(self.db, "bot.menu", telegram_id=999, summary="Menu")
        self.db.commit()
        known, stranger = self.rows()
        self.assertEqual((known.kind, known.user_id), ("bot", 1))
        self.assertEqual((stranger.user_id, stranger.telegram_id), (None, 999))

    def test_content_never_fails(self):
        record(
            self.db,
            "order.paid",
            summary="a\x00b\ud800" + "x" * 10_000,
            details={
                "when": datetime(2026, 1, 4),
                "price": Decimal("1.5"),
                "bad": "\x00\ud800",
                "nan": float("nan"),
                "o": object(),
                3: {"set": {1}},
            },
        )
        self.db.commit()
        row = self.rows()[0]
        self.assertEqual(len(row.summary), 500)
        text = json.dumps(row.details, ensure_ascii=False, allow_nan=False)
        self.assertNotIn("\\u0000", text)
        self.assertNotIn("\x00", row.summary)
        (row.summary + text + row.search_text).encode("utf-8")
        self.assertEqual(row.details["when"], "2026-01-04T00:00:00")

    def test_a_number_the_column_cannot_hold_is_left_out(self):
        record(self.db, "bot.button", order_id=10**30, summary="x")
        self.db.commit()
        self.assertIsNone(self.rows()[0].order_id)

    def test_record_does_not_flush_or_load_the_user(self):
        pending = User(username="other_one")
        self.db.add(pending)
        record(self.db, "order.paid", user_id=1, summary="x")
        self.assertIn(pending, self.db.new)
        self.assertFalse([o for o in self.db.identity_map.values() if type(o) is User])

    def test_a_given_time_is_kept(self):
        record(self.db, "bot.menu", created_at=datetime(2026, 1, 4), summary="x")
        self.db.commit()
        self.assertEqual(self.rows()[0].created_at, datetime(2026, 1, 4))


class RecordNowTest(ActivityCase):
    def test_it_saves_alone_with_the_callers_actor(self):
        self.db.info["actor"] = Actor("admin", "boss")
        record_now("admin.signed_in", db=self.db, summary="x")
        self.db.rollback()
        self.assertEqual([r.actor_name for r in self.rows()], ["boss"])

    def test_the_given_actor_wins(self):
        record_now(
            "admin.signed_in", db=self.db, actor=Actor("admin", "me"), summary="x"
        )
        self.assertEqual(self.rows()[0].actor_name, "me")

    def test_record_now_never_raises_and_logs_the_class_only(self):
        error = OperationalError("INSERT secret-statement", {}, Exception("secret"))
        with patch.object(Session, "commit", side_effect=error):
            with self.assertLogs("uvicorn.default", "ERROR") as logs:
                record_now("admin.signed_in", db=self.db, summary="x")
        self.assertIn("OperationalError", logs.output[0])
        self.assertNotIn("secret", "".join(logs.output))


class TextTest(unittest.TestCase):
    def test_persian_and_arabic_forms_match(self):
        self.assertEqual(search_words("علي كريم ٣٤۵"), search_words("علی کریم 345"))
        self.assertEqual(search_words("آرزو أحمد"), search_words("ارزو احمد"))
        self.assertEqual(search_words("Sara_X (@s-x)"), ["sara", "x", "s", "x"])
        self.assertEqual(search_words("!!! & | :*"), [])

    def test_an_amount_with_or_without_commas(self):
        for text in ("1,200,000", "1200000", "۱٬۲۰۰٬۰۰۰", "۱،۲۰۰،۰۰۰"):
            self.assertEqual(search_words(text), ["1200000"])
        self.assertEqual(search_words("5,12 a,100"), ["5", "12", "a", "100"])


class ActorTest(unittest.TestCase):
    def test_actor_does_not_leak(self):
        @as_job("expire")
        def job():
            self.assertEqual(current(), Actor("system", "expire"))
            raise ValueError

        with self.assertRaises(ValueError):
            job()
        self.assertEqual(current(), Actor("system", None))

    def test_reset_brings_the_previous_actor_back(self):
        token = set_actor(Actor("customer", "111"))
        with acting("admin", "boss"):
            self.assertEqual(current().name, "boss")
        self.assertEqual(current().name, "111")
        reset_actor(token)
        self.assertEqual(current(), Actor("system", None))

    def test_the_panel_login_names_the_admin_on_the_session(self):
        db = SimpleNamespace(info={})
        payload = {"username": "boss", "is_sudo": True}
        with (
            patch("src.admins.schemas.get_admin_payload", return_value=payload),
            patch("src.admins.schemas.SUDOERS", {"boss": "x"}),
        ):
            Admin.get_current(db=db, token="t")
        self.assertEqual(current(db), Actor("admin", "boss"))


class ChangesTest(unittest.TestCase):
    def test_diff_shows_listed_fields_and_only_names_the_rest(self):
        self.assertEqual(
            diff(
                "host",
                {"port": 1, "password": "old"},
                {"port": 2, "password": "new"},
            ),
            {"changed": {"port": [1, 2]}, "also_changed": ["password"]},
        )
        self.assertEqual(diff("host", {"port": 1}, {"port": 1}), {})

    def test_part_of_a_second_is_no_edit(self):
        stored = datetime(2026, 5, 1, 10, 0, 0, 123456)
        sent_back = stored.replace(microsecond=123000)
        self.assertEqual(
            diff("account", {"expired_at": stored}, {"expired_at": sent_back}), {}
        )
        later = stored.replace(second=1)
        for value in (later, None):
            self.assertIn(
                "changed",
                diff("account", {"expired_at": stored}, {"expired_at": value}),
            )

    def test_snapshot_keeps_ids_of_related_rows(self):
        row = SimpleNamespace(
            price=5, host_zones=[SimpleNamespace(id=2), SimpleNamespace(id=1)]
        )
        self.assertEqual(snapshot("service", row), {"price": 5, "host_zones": [1, 2]})


if __name__ == "__main__":
    unittest.main()
