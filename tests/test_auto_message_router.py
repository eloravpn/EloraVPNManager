"""Automatic messages admin API. Endpoint functions are called directly."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.routing import APIRoute
from pydantic import ValidationError
from sqlalchemy import event

import src.auto_message.router as router
import src.auto_message.service as service
from src import app
from src.admins.schemas import Admin
from src.auto_message.audience import matches
from src.auto_message.models import AutoMessage, AutoMessageSend
from src.auto_message.schemas import (
    DEFAULTS,
    AutoMessageKind,
    AutoMessageTest,
    AutoMessageUpdate,
)
from src.discount.models import DiscountCode
from src.notification.schemas import NotificationStatus
from tests.auto_message_db import AutoMessageTestCase

ADMIN = Admin(username="boss")
RENEW, TEST, WIN = (
    AutoMessageKind.renew_early,
    AutoMessageKind.test_to_paid,
    AutoMessageKind.win_back,
)
GOOD = "Hi {first_name} {discount_code}"


def error_of(call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except HTTPException as error:
        return error
    raise AssertionError("no HTTPException")


class RouterCase(AutoMessageTestCase):
    def setUp(self):
        super().setUp()
        for kind, values in DEFAULTS.items():
            self.db.add(AutoMessage(kind=kind, enabled=False, **values))
        self.db.commit()
        patcher = patch.object(service.config, "TEST_SERVICE_ID", 5)
        patcher.start()
        self.addCleanup(patcher.stop)

    def body(self, kind=RENEW, **fields):
        values = dict(
            enabled=False,
            offer_id=None,
            days=DEFAULTS[kind]["days"],
            repeat_days=DEFAULTS[kind]["repeat_days"],
            daily_limit=10,
            message=GOOD,
        )
        values.update(fields)
        return AutoMessageUpdate(**values)

    def put(self, kind=RENEW, **fields):
        return router.update_message(
            kind, self.body(kind, **fields), db=self.db, admin=ADMIN
        )

    def row(self, kind=RENEW):
        self.db.expire_all()
        return self.db.get(AutoMessage, kind)

    def card(self, kind=RENEW):
        data = router.list_messages(db=self.db, admin=ADMIN)
        return [m for m in data["messages"] if m["kind"] == kind][0]


class RoutesTest(RouterCase):
    def test_routes_are_registered_and_need_an_admin(self):
        paths = app.openapi()["paths"]
        self.assertIn("/api/auto-messages", paths)
        self.assertIn("/api/auto-messages/{kind}", paths)
        self.assertIn("/api/auto-messages/{kind}/test", paths)

        def calls(dependant):
            for dep in dependant.dependencies:
                yield dep.call
                yield from calls(dep)

        routes = [
            r for r in router.auto_message_router.routes if isinstance(r, APIRoute)
        ]
        self.assertEqual(len(routes), 3)
        for route in routes:
            with self.subTest(route=route.path):
                self.assertIn(Admin.get_current, list(calls(route.dependant)))

    def test_the_default_messages_pass_the_validator(self):
        for kind, values in DEFAULTS.items():
            with self.subTest(kind=kind):
                service.validate_message(kind, values["message"])

    def test_an_unknown_kind_is_a_validation_error(self):
        route = [
            r
            for r in router.auto_message_router.routes
            if r.path.endswith("/{kind}") and "PUT" in r.methods
        ][0]
        kind_field = [f for f in route.dependant.path_params if f.name == "kind"][0]
        _, errors = kind_field.validate("nope", {}, loc=("path", "kind"))
        self.assertTrue(errors)


class ListTest(RouterCase):
    def test_three_cards_in_order_with_flags(self):
        data = router.list_messages(db=self.db, admin=ADMIN)
        self.assertEqual([m["kind"] for m in data["messages"]], [RENEW, TEST, WIN])
        self.assertTrue(data["has_test_service"])
        first = data["messages"][0]
        self.assertEqual(first["blocked_reason"], "No discount offer is chosen.")
        self.assertEqual(first["results"]["all_time"]["sent"], 0)
        self.assertIsNone(first["offer_name"])

    def test_the_test_kind_is_blocked_without_a_test_service(self):
        with patch.object(service.config, "TEST_SERVICE_ID", 0):
            data = router.list_messages(db=self.db, admin=ADMIN)
        self.assertFalse(data["has_test_service"])
        self.assertEqual(
            data["messages"][1]["blocked_reason"], "No free test service is set up."
        )

    def test_offer_flags_and_blocked_reasons(self):
        offer = self.personal_offer(name="Back", ends_at=None, min_purchases=1)
        balance = self.personal_offer(min_balance=5, channel="c")
        valid = self.personal_offer(valid_days=7)
        self.put(RENEW, offer_id=balance.id)
        self.assertFalse(self.card(RENEW)["offer_has_customer_rules"])
        self.put(RENEW, offer_id=valid.id)
        self.assertTrue(self.card(RENEW)["offer_has_end"])
        self.put(WIN, days=30, repeat_days=90, offer_id=offer.id, enabled=True)
        card = self.card(WIN)
        self.assertEqual(card["offer_name"], "Back")
        self.assertTrue(card["offer_has_customer_rules"])
        self.assertFalse(card["offer_has_end"])
        self.assertIsNone(card["blocked_reason"])
        offer.active = False
        self.db.commit()
        self.assertEqual(
            self.card(WIN)["blocked_reason"], "The discount offer is paused."
        )
        offer.active = True
        offer.ends_at = datetime.utcnow() - timedelta(days=1)
        self.db.commit()
        card = self.card(WIN)
        self.assertTrue(card["offer_has_end"])
        self.assertEqual(card["blocked_reason"], "The discount offer has ended.")

    def test_matching_uses_the_clock_each_kind_sends_with(self):
        seen = {}

        def fake(db, setting, clock):
            seen[setting.kind] = clock
            return [1, 2]

        with patch.object(service, "matches", fake):
            data = router.list_messages(db=self.db, admin=ADMIN)
        self.assertEqual([m["matching"] for m in data["messages"]], [2, 2, 2])
        local, utc = seen[RENEW], seen[TEST]
        self.assertEqual(seen[WIN], utc)
        # the local clock is the machine's, the others are UTC
        self.assertLess(abs(local - datetime.now()), timedelta(seconds=5))
        self.assertLess(abs(utc - datetime.utcnow()), timedelta(seconds=5))

    def test_matching_equals_the_audience(self):
        user = self.make_user()
        self.make_account(user, datetime.now() + timedelta(days=2))
        self.db.commit()
        row = self.row(RENEW)
        self.assertEqual(
            self.card(RENEW)["matching"], len(matches(self.db, row, datetime.now()))
        )
        self.assertEqual(self.card(RENEW)["matching"], 1)


class ResultsTest(RouterCase):
    def sent(
        self, kind, offer, user, occasion, status=NotificationStatus.sent, when=None
    ):
        code = self.make_code(offer, user=user)
        note = self.notification(user, status)
        log = self.log(code, user, kind, occasion, notification_id=note.id)
        if when:
            log.created_at = when
        return code

    def test_none_then_some(self):
        self.assertEqual(
            self.card()["results"]["all_time"], dict(sent=0, used=0, sales=0, cost=0)
        )
        offer = self.personal_offer()
        a, b = self.make_user(), self.make_user()
        code = self.sent(WIN, offer, a, "1:1")
        self.sent(WIN, offer, b, "2:1", when=datetime.utcnow() - timedelta(days=40))
        self.sent(WIN, offer, self.make_user(), "3:1", status=NotificationStatus.failed)
        self.make_use(offer, code, a, paid=400_000)
        self.db.commit()
        results = self.card(WIN)["results"]
        self.assertEqual(
            results["all_time"], dict(sent=2, used=1, sales=400_000, cost=100_000)
        )
        self.assertEqual(
            results["last_30_days"], dict(sent=1, used=1, sales=400_000, cost=100_000)
        )
        self.assertEqual(self.card(TEST)["results"]["all_time"]["sent"], 0)

    def test_an_old_send_with_a_recent_use_counts_only_for_all_time(self):
        offer = self.personal_offer()
        user = self.make_user()
        code = self.sent(
            WIN, offer, user, "1:1", when=datetime.utcnow() - timedelta(days=40)
        )
        self.make_use(offer, code, user, paid=300_000)
        self.db.commit()
        results = self.card(WIN)["results"]
        self.assertEqual(results["all_time"]["used"], 1)
        self.assertEqual(results["last_30_days"]["used"], 0)

    def test_a_use_of_an_undelivered_send_is_not_counted(self):
        offer = self.personal_offer()
        user = self.make_user()
        code = self.sent(WIN, offer, user, "1:1", status=NotificationStatus.failed)
        self.make_use(offer, code, user)
        self.db.commit()
        self.assertEqual(
            self.card(WIN)["results"]["all_time"], dict(sent=0, used=0, sales=0, cost=0)
        )

    def test_a_deleted_customer_does_not_break_the_page(self):
        offer = self.personal_offer()
        user = self.make_user()
        code = self.sent(WIN, offer, user, "1:1")
        self.make_use(offer, code, user)
        self.db.commit()
        self.db.delete(user)
        self.db.commit()
        results = self.card(WIN)["results"]["all_time"]
        self.assertGreaterEqual(results["sent"], 0)  # no error, whatever was kept

    def test_the_results_take_two_queries_however_many_sends(self):
        offer = self.personal_offer()
        for n in range(6):
            user = self.make_user()
            kind = (RENEW, TEST, WIN)[n % 3]
            code = self.sent(kind, offer, user, f"{n}:1")
            self.make_use(offer, code, user)
        self.db.commit()
        statements = []

        def count(conn, cursor, statement, *rest):
            statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", count)
        try:
            service._result_sets(self.db, datetime.utcnow())
        finally:
            event.remove(self.engine, "before_cursor_execute", count)
        self.assertEqual(len(statements), 2)


class UpdateTest(RouterCase):
    def test_every_range_edge(self):
        cases = [
            (RENEW, "days", 3, 14),
            (TEST, "days", 0, 14),
            (WIN, "days", 7, 365),
            (WIN, "repeat_days", 30, 365),
            (RENEW, "daily_limit", 1, 1000),
        ]
        for kind, field, low, high in cases:
            for value in (low, high):
                with self.subTest(kind=kind, field=field, ok=value):
                    self.put(kind, **{field: value})
            for value in (low - 1, high + 1):
                with self.subTest(kind=kind, field=field, bad=value):
                    self.assertEqual(
                        error_of(self.put, kind, **{field: value}).status_code, 400
                    )

    def test_repeat_days_only_means_something_for_win_back(self):
        self.put(RENEW, repeat_days=5)
        self.assertIsNone(self.row(RENEW).repeat_days)
        self.put(WIN, days=30, repeat_days=None)
        self.assertEqual(self.row(WIN).repeat_days, 90)

    def test_stores_the_admin_and_the_values(self):
        self.put(RENEW, days=5, daily_limit=7, message="x {discount_code}")
        row = self.row(RENEW)
        self.assertEqual((row.days, row.daily_limit, row.modified_by), (5, 7, "boss"))
        self.assertEqual(row.message, "x {discount_code}")

    def test_enabling_needs_an_active_or_scheduled_personal_offer(self):
        self.assertIn(
            "Choose a discount offer", error_of(self.put, enabled=True).detail
        )
        shared = self.make_offer()
        self.assertEqual(
            error_of(self.put, enabled=True, offer_id=shared.id).status_code, 400
        )
        ended = self.personal_offer(ends_at=datetime.utcnow() - timedelta(days=1))
        self.assertIn(
            "ended", error_of(self.put, enabled=True, offer_id=ended.id).detail
        )
        paused = self.personal_offer(active=False)
        self.assertEqual(
            error_of(self.put, enabled=True, offer_id=paused.id).status_code, 400
        )
        soon = self.personal_offer(starts_at=datetime.utcnow() + timedelta(days=1))
        self.put(enabled=True, offer_id=soon.id)
        self.assertTrue(self.row().enabled)

    def test_an_unknown_offer_is_a_400_even_when_switching_off(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                error = error_of(self.put, enabled=enabled, offer_id=99999)
                self.assertEqual(error.status_code, 400)

    def test_switching_off_and_editing_text_work_after_the_offer_ended(self):
        offer = self.personal_offer()
        self.put(enabled=True, offer_id=offer.id)
        offer.ends_at = datetime.utcnow() - timedelta(days=1)
        self.db.commit()
        self.put(enabled=True, offer_id=offer.id, message="new {discount_code}")
        self.assertEqual(self.row().message, "new {discount_code}")
        self.put(enabled=False, offer_id=offer.id)
        self.assertFalse(self.row().enabled)
        self.assertEqual(
            error_of(self.put, enabled=True, offer_id=offer.id).status_code, 400
        )

    def test_the_test_kind_needs_a_test_service(self):
        offer = self.personal_offer()
        with patch.object(service.config, "TEST_SERVICE_ID", 0):
            error = error_of(self.put, TEST, enabled=True, offer_id=offer.id)
            self.put(TEST, enabled=False, offer_id=offer.id)
        self.assertIn("test service", error.detail)

    def test_message_rules(self):
        too_long = "{discount_code}" + "a" * 4090
        for kind, message, ok in (
            (RENEW, "{service_name} {days_left} {discount_code}", True),
            (WIN, "{service_name} {discount_code}", False),
            (TEST, "{days_left} {discount_code}", False),
            (RENEW, "no code", False),
            (RENEW, too_long, False),
            (RENEW, "x" * 4000 + "{first_name}{discount_code}", False),
            (RENEW, "<b>{discount_code}</b>", True),
        ):
            with self.subTest(kind=kind, message=message[:30]):
                if ok:
                    service.validate_message(kind, message)
                else:
                    with self.assertRaises(service.AutoMessageError):
                        service.validate_message(kind, message)

    def test_telegram_html_rules(self):
        bad = [
            "<b>{discount_code}",
            "{discount_code}</b>",
            "<b><i>{discount_code}</b></i>",
            "<div>{discount_code}</div>",
            "<a>{discount_code}</a>",
            "a < b {discount_code}",
            "<!-- x -->{discount_code}",
            "<!DOCTYPE html>{discount_code}",
            '<a href="https://x/{discount_code}">t</a>',
            '<span class="x">{discount_code}</span>',
            "<br/>{discount_code}",
            "<b {discount_code}",
            "{discount_code} <b",
            "{discount_code} </b",
            "{discount_code} <",
            "{discount_code} <!--",
            '{discount_code} <a href="x>',
            "{discount_code}</>",
        ]
        good = [
            "<b>x</b> <i>y</i> <u>z</u> <s>w</s> <code>{discount_code}</code>",
            '<a href="https://example.com">t</a> {discount_code}',
            '<span class="tg-spoiler">s</span> <tg-spoiler>t</tg-spoiler> {discount_code}',
            "<pre>p</pre><blockquote>q</blockquote> {discount_code} a &lt; b",
            '<tg-emoji emoji-id="1">x</tg-emoji>{discount_code}',
        ]
        for text in bad:
            with self.subTest(bad=text):
                with self.assertRaises(service.AutoMessageError):
                    service.validate_message(RENEW, text)
        for text in good:
            with self.subTest(good=text):
                service.validate_message(RENEW, text)

    def test_the_body_limits_the_message_length(self):
        with self.assertRaises(ValidationError):
            self.body(message="a" * 4097)
        with self.assertRaises(ValidationError):
            self.body(message="")


class TestSendTest(RouterCase):
    def send(self, kind=RENEW, message=GOOD, offer_id=None, error=None):
        sent = []

        def deliver(chat_id, text, markup, photo_url=None):
            sent.append((text, markup))
            return error

        with patch.object(service, "deliver_to_admin", deliver):
            result = router.test_message(
                kind,
                AutoMessageTest(message=message, offer_id=offer_id),
                db=self.db,
                admin=ADMIN,
            )
        return result, sent

    def test_sends_a_sample_while_off_and_unsaved(self):
        result, sent = self.send(
            message="{service_name} {days_left} {discount_code} {first_name}"
        )
        self.assertEqual(result, {"ok": True, "error": None})
        text, markup = sent[0]
        self.assertEqual(text, "Sample service 3 SAMPLE-CODE Admin")
        button = markup.keyboard[0][0]
        self.assertEqual(button.callback_data, "dc:use:SAMPLE-CODE")
        self.assertFalse(self.row().enabled)

    def test_the_others_have_no_service_name(self):
        _, sent = self.send(WIN, message="{discount_code}")
        self.assertEqual(sent[0][0], "SAMPLE-CODE")

    def test_creates_nothing(self):
        self.send()
        self.assertEqual(self.db.query(AutoMessageSend).count(), 0)
        self.assertEqual(self.db.query(DiscountCode).count(), 0)

    def test_telegram_errors_come_back_as_text(self):
        result, _ = self.send(error="chat not found")
        self.assertEqual(result, {"ok": False, "error": "chat not found"})

    def test_a_bad_message_or_offer_is_a_400(self):
        self.assertEqual(error_of(self.send, message="no code").status_code, 400)
        self.assertEqual(error_of(self.send, offer_id=99999).status_code, 400)
        shared = self.make_offer()
        self.assertEqual(error_of(self.send, offer_id=shared.id).status_code, 400)

    def test_without_a_configured_bot_the_error_says_so(self):
        with patch("src.campaign.service.utils.bot", None):
            result = router.test_message(
                RENEW,
                AutoMessageTest(message=GOOD),
                db=self.db,
                admin=ADMIN,
            )
        self.assertFalse(result["ok"])
        self.assertIn("not configured", result["error"])
