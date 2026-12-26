import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from src.activity import service
from src.activity.actions import BOT_ACTIONS, EVENTS
from src.activity.actor import acting
from src.activity.router import activity_router
from src.activity.service import record, search
from tests.asgi import make_app, request
from tests.test_activity_core import ActivityCase

T = datetime(2026, 1, 4, 12)


class SearchCase(ActivityCase):
    def add(self, action="order.paid", at=T, **fields):
        fields.setdefault("summary", "x")
        record(self.db, action, created_at=at, **fields)
        self.db.commit()

    def found(self, **filters):
        return [row.summary for row in search(self.db, **filters)[0]]


class SearchTest(SearchCase):
    def test_each_filter(self):
        with acting("admin", "boss"):
            self.add(summary="a", user_id=1, order_id=5, payment_id=6, account_id=7)
        self.add("bot.menu", T + timedelta(days=1), summary="b", result="failed")
        for filters in (
            {"kind": "event"},
            {"action": "order.paid"},
            {"actor_type": "admin"},
            {"result": "ok"},
            {"user_id": 1},
            {"order_id": 5},
            {"payment_id": 6},
            {"account_id": 7},
            {"end_date": T + timedelta(days=1)},  # the end is left out
            {"q": "sara"},
            {"kind": "event", "q": "a"},
        ):
            with self.subTest(filters):
                self.assertEqual(self.found(**filters), ["a"])
        self.assertEqual(self.found(start_date=T + timedelta(days=1)), ["b"])
        self.assertEqual(self.found(kind="bot", order_id=5), [])
        self.assertEqual(self.found(), ["b", "a"])

    def test_words_match_from_their_start_in_any_order(self):
        self.add(summary="Order 812, Sara Karimi علي")
        self.assertEqual(len(self.found(q="kar SAR")), 1)
        self.assertEqual(len(self.found(q="علی ۸۱")), 1)
        self.assertEqual(self.found(q="ara"), [])
        self.assertEqual(self.found(q="sara nobody"), [])

    def test_only_punctuation_finds_nothing(self):
        self.add()
        self.assertEqual(self.found(q="!!!"), [])

    def test_pages_have_no_gap_or_repeat(self):
        for n in range(120):
            self.add(at=T if n < 60 else T + timedelta(minutes=n), summary=str(n))
        seen, cursor = [], None
        for page in range(3):
            rows, cursor = search(self.db, cursor=cursor)
            seen += [row.summary for row in rows]
            self.add(at=T + timedelta(days=1), summary="new")
        self.assertIsNone(cursor)
        self.assertEqual(seen, [str(n) for n in reversed(range(120))])

    def test_pages_of_a_word_search_whether_it_is_rare_or_common(self):
        for n in range(7):
            self.add(at=T + timedelta(minutes=n // 2), summary=f"word {n}")
        for few in (3, 100):
            with self.subTest(few=few), patch.object(service, "FEW", few):
                first, cursor = search(self.db, q="word", limit=4)
                second, end = search(self.db, q="word", limit=4, cursor=cursor)
                self.assertEqual(
                    [row.summary for row in first + second],
                    [f"word {n}" for n in reversed(range(7))],
                )
                self.assertIsNone(end)


class RouterTest(SearchCase):
    def setUp(self):
        super().setUp()
        self.app = make_app(activity_router, self.db)

    def get(self, **params):
        return request(self.app, "GET", "/api/activity", params)

    def test_items_and_next(self):
        self.add(summary="a", user_id=1, amount=-5, details={"reason": "r"})
        self.add(summary="b")
        status, body = self.get(limit=1)
        self.assertEqual((status, body["items"][0]["summary"]), (200, "b"))
        status, body = self.get(limit=1, cursor=body["next"])
        item = body["items"][0]
        self.assertEqual((item["summary"], body["next"]), ("a", None))
        self.assertEqual(item["details"], {"reason": "r"})
        self.assertEqual((item["amount"], item["user_name"]), (-5, "Sara K"))
        self.assertNotIn("search_text", item)

    def test_dates_with_a_time_zone(self):
        self.add(summary="a")
        self.assertEqual(
            len(self.get(start_date="2026-01-04T15:30:00+03:30")[1]["items"]), 1
        )
        self.assertEqual(
            len(self.get(start_date="2026-01-04T15:30:01+03:30")[1]["items"]), 0
        )

    def test_odd_search_text_is_no_error(self):
        for q in ("a & | :* ' \\ %", "\x00", "x" * 200, "1e5", ""):
            with self.subTest(q):
                self.assertEqual(self.get(q=q)[0], 200)

    def test_bad_values_are_refused(self):
        for params in (
            {"cursor": "x"},
            {"cursor": "2026-01-04T12:00:00"},
            {"cursor": f"2026-01-04T12:00:00_{10**30}"},
            {"cursor": "2026-01-04T12:00:00+03:30_1"},
            {"limit": 101},
            {"limit": 0},
            {"q": "x" * 201},
            {"order_id": 10**30},
            {"kind": "other"},
        ):
            with self.subTest(params):
                self.assertEqual(self.get(**params)[0], 422)

    def test_actions(self):
        status, body = request(self.app, "GET", "/api/activity/actions")
        self.assertEqual((status, len(body)), (200, len(EVENTS) + len(BOT_ACTIONS)))
        self.assertIn(
            {"action": "bot.menu", "label": "Menu button", "kind": "bot"}, body
        )

    def test_needs_a_signed_in_admin(self):
        app = make_app(activity_router, self.db, signed_in=False)
        for path in ("/api/activity", "/api/activity/actions"):
            self.assertEqual(request(app, "GET", path)[0], 401)

    def test_the_app_serves_it(self):
        from src import app

        paths = [route.path for route in app.routes]
        self.assertIn("/api/activity", paths)


if __name__ == "__main__":
    unittest.main()
