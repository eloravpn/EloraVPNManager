"""Phase 3A: the "history" screens (journey review S-05)."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from src.commerce.models import Order, Payment, Service, Transaction
from src.commerce.schemas import (
    OrderStatus,
    PaymentStatus,
    TransactionType,
)
from src.telegram.user import history_messages as hm
from tests.test_phase1_bot_conversation import api_error
from tests.test_phase3_screens import OTHER, ScreensCase

NOW = datetime(2026, 12, 1, 12, 0)


class HistoryTest(ScreensCase):
    def setUp(self):
        super().setUp()
        self.n = 0

    def when(self):
        self.n += 1
        return NOW + timedelta(minutes=self.n)

    def tx(self, user_id=1, amount=1000, kind=TransactionType.payment, **kw):
        row = Transaction(
            user_id=user_id,
            amount=amount,
            type=kind,
            created_at=self.when(),
            description=kw.pop("description", "d"),
            **kw,
        )
        self.db.add(row)
        self.db.commit()
        return row

    def order(self, user_id=1, status=OrderStatus.completed, **kw):
        row = Order(user_id=user_id, status=status, created_at=self.when(), **kw)
        row.total = kw.get("total", 5000)
        self.db.add(row)
        self.db.commit()
        return row

    def pay(self, user_id=1, status=PaymentStatus.paid, **kw):
        row = Payment(user_id=user_id, status=status, created_at=self.when(), **kw)
        self.db.add(row)
        self.db.commit()
        return row

    def view(self, kind, chat=None):
        self.bot.edit_message_text.reset_mock()
        self.bot.answer_callback_query.reset_mock()
        if chat:
            self.press_as(chat, f"history:{kind}")
        else:
            self.press(f"history:{kind}")
        call = self.bot.edit_message_text.call_args
        return call.kwargs["text"] if call else None

    def buttons(self):
        markup = self.bot.edit_message_text.call_args.kwargs["reply_markup"]
        return [b.callback_data for row in markup.keyboard for b in row]

    # -- isolation
    def test_each_view_shows_only_the_callers_rows(self):
        mine = [
            self.tx(amount=1111).id,
            self.order(total=2222).id,
            self.pay(total=3333),
        ]
        self.tx(user_id=2, amount=9991)
        self.order(user_id=2, total=9992)
        self.pay(user_id=2, total=9993)
        for kind in ("tx", "orders", "payments"):
            with self.subTest(kind=kind):
                text = self.view(kind)
                self.assertNotIn("999", text)
        self.assertIn("1,111", self.view("tx"))
        self.assertIn("2,222", self.view("orders"))
        self.assertIn("3,333", self.view("payments"))
        self.assertIn("9,991", self.view("tx", chat=OTHER))

    def test_an_unknown_customer_gets_an_answer_and_no_data(self):
        self.tx(amount=1111)
        with patch("src.commerce.service.get_transactions") as get:
            self.press_as(777, "history:tx")
            get.assert_not_called()
        self.bot.edit_message_text.assert_not_called()
        self.bot.answer_callback_query.assert_called_once()

    def test_the_query_always_filters_on_the_user(self):
        with patch("src.commerce.service.get_orders", return_value=[]) as get:
            self.view("orders")
        kwargs = get.call_args.kwargs
        self.assertEqual(kwargs["user_id"], 1)
        self.assertEqual(kwargs["limit"], 10)
        self.assertFalse(kwargs["return_with_count"])

    # -- content
    def test_the_last_ten_newest_first_with_the_balance(self):
        for amount in range(1, 14):
            self.tx(amount=amount * 1000, order_id=amount)
        self.db.get(
            __import__("src.users.models", fromlist=["User"]).User, 1
        ).balance = 42_000
        self.db.commit()
        text = self.view("tx")
        self.assertEqual(text.count("#"), 10)
        self.assertLess(text.index("13,000"), text.index("4,000"))
        self.assertNotIn("#3\n", text)
        self.assertIn("42,000", text)

    def test_every_enum_value_has_a_label_and_is_shown(self):
        for status in OrderStatus:
            self.order(status=status)
        for status in PaymentStatus:
            self.pay(status=status, total=100)
        for kind in TransactionType:
            self.tx(kind=kind)
        for table, enum, kind in (
            (hm.ORDER_STATUS, OrderStatus, "orders"),
            (hm.PAYMENT_STATUS, PaymentStatus, "payments"),
            (hm.TX_TYPE, TransactionType, "tx"),
        ):
            self.assertEqual(set(table), {e.value for e in enum})
            text = self.view(kind)
            for member in enum:
                self.assertIn(table[member.value], text)
                self.assertNotIn(member.value, text)

    def test_empty_lists_say_so(self):
        for kind in ("orders", "payments"):
            self.assertIn(hm.EMPTY, self.view(kind))

    def test_hostile_text_is_escaped_and_descriptions_are_never_shown(self):
        service = Service(id=3, name="<b>x</b>&<script>", duration=1)
        self.db.add(service)
        self.db.commit()
        self.order(service_id=3)
        self.tx(description="<a href='http://evil'>admin note</a>")
        self.pay(
            status=PaymentStatus.canceled,
            total=500,
            reject_reason="<i>bad</i> receipt",
            receipt_file_id="FILE-ID-1",
            receipt_fingerprint="FP-1",
            reviewed_by_admin_id=555,
        )
        orders = self.view("orders")
        self.assertIn("&lt;b&gt;x&lt;/b&gt;&amp;&lt;script&gt;", orders)
        self.assertNotIn("<b>x", orders)
        self.assertNotIn("admin note", self.view("tx"))
        payments = self.view("payments")
        self.assertIn("&lt;i&gt;bad&lt;/i&gt; receipt", payments)
        for secret in ("FILE-ID-1", "FP-1", "555", "http"):
            self.assertNotIn(secret, payments)

    def test_a_deleted_service_and_none_amounts_do_not_break_it(self):
        self.order(service_id=99)  # no such service
        self.order(total=None)
        self.pay(total=None)
        self.tx(amount=None)
        for kind in ("tx", "orders", "payments"):
            with self.subTest(kind=kind):
                self.assertTrue(self.view(kind))

    def test_the_text_stays_under_the_telegram_limit(self):
        long_name = "ن" * 128
        self.db.add(Service(id=3, name=long_name, duration=1))
        self.db.commit()
        for _ in range(12):
            self.order(service_id=3)
            self.pay(
                status=PaymentStatus.canceled,
                total=10**12,
                reject_reason="ر" * 300,
            )
        for kind in ("orders", "payments", "tx"):
            self.assertLess(len(self.view(kind)), 4096)

    # -- buttons and answers
    def test_each_view_links_to_the_other_two(self):
        for kind, others in (
            ("tx", {"history:orders", "history:payments"}),
            ("orders", {"history:tx", "history:payments"}),
            ("payments", {"history:tx", "history:orders"}),
        ):
            with self.subTest(kind=kind):
                self.view(kind)
                self.assertEqual(set(self.buttons()), others)

    def test_unknown_kinds_are_answered_and_ignored(self):
        for data in (
            "history:",
            "history:other",
            "history:tx:5",
            "history:" + "9" * 5000,
            "history:TX",
        ):
            with self.subTest(data=data[:30]):
                self.bot.answer_callback_query.reset_mock()
                self.press(data)
                self.bot.edit_message_text.assert_not_called()
                self.bot.answer_callback_query.assert_called_once()

    def test_an_unchanged_view_answers_with_a_toast(self):
        self.bot.edit_message_text.side_effect = api_error(
            "Bad Request: message is not modified"
        )
        self.press("history:tx")
        self.assertEqual(self.toasts(), [hm.NOT_CHANGED])

    def test_a_failing_edit_still_answers_the_tap(self):
        for error in (api_error("message to edit not found"), RuntimeError("x")):
            with self.subTest(error=error):
                self.bot.answer_callback_query.reset_mock()
                self.bot.edit_message_text.side_effect = error
                self.press("history:orders")
                self.assertEqual(self.toasts(), [hm.FAILED])


if __name__ == "__main__":
    unittest.main()
