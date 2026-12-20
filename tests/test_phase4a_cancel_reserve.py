"""Phase 4A (S-10): a customer cancels their own paid reserve from the service
details, and the money comes back once, with one message."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from src.commerce import service as commerce_service
from src.commerce.models import Order, Service, Transaction
from src.commerce.schemas import OrderStatus, TransactionType
from src.telegram.user import messages
from src.users.models import User
from tests.test_phase3_screens import OTHER, ScreensCase


class CancelReserveBotTest(ScreensCase):
    def setUp(self):
        super().setUp()
        self.db.add(Service(id=7, name="<Gold>", duration=30, price=100000, discount=0))
        self.db.commit()
        # the refund notice goes through the notification table, which SQLite lacks here
        patcher = patch.object(commerce_service, "_send_notification")
        self.notice = patcher.start()
        self.addCleanup(patcher.stop)

    def reserve(self, account, user_id=1, total=100000, discount=20000):
        account.modified_at = datetime.utcnow() - timedelta(hours=1)
        order = Order(
            user_id=user_id,
            account_id=account.id,
            service_id=7,
            status=OrderStatus.paid,
            duration=30,
            data_limit=0,
            ip_limit=1,
            total=total,
            total_discount_amount=discount,
            created_at=datetime.utcnow(),
        )
        self.db.add(order)
        self.db.flush()
        self.db.add(
            Transaction(
                user_id=user_id,
                order_id=order.id,
                amount=-(total - discount),
                description="paid",
                type=TransactionType.order,
            )
        )
        self.db.commit()
        return order

    def balance(self, user_id=1):
        self.db.expire_all()
        return self.db.get(User, user_id).balance

    def status(self, order):
        self.db.expire_all()
        return self.db.get(Order, order.id).status

    def keyboard_data(self):
        markup = self.bot.edit_message_text.call_args.kwargs["reply_markup"]
        return [b.callback_data for row in markup.keyboard for b in row]

    # -- the service details

    def test_the_details_offer_cancel_only_with_a_reserve(self):
        account = self.account()
        self.press(f"account_detail:{account.id}")
        self.assertNotIn(f"cancel_reserve:{account.id}", self.keyboard_data())
        self.reserve(account)
        self.press(f"account_detail:{account.id}")
        self.assertIn(f"cancel_reserve:{account.id}", self.keyboard_data())

    def test_every_button_fits_telegram_limit(self):
        account = self.account(enable=True)
        order = self.reserve(account)
        self.press(f"cancel_reserve:{account.id}")
        for data in self.keyboard_data():
            self.assertLessEqual(len(data.encode()), 64, data)
        self.assertLessEqual(len(f"cancel_reserve_ok:{10**18}:{10**18}".encode()), 64)
        self.assertIn(
            f"cancel_reserve_ok:{account.id}:{order.id}", self.keyboard_data()
        )

    # -- the confirmation

    def test_the_confirmation_shows_the_plan_and_the_amount_and_changes_nothing(self):
        account = self.account()
        order = self.reserve(account)
        self.press(f"cancel_reserve:{account.id}")
        text = self.bot.edit_message_text.call_args.kwargs["text"]
        self.assertIn("&lt;Gold&gt;", text)
        self.assertIn("80,000", text)
        self.assertEqual(self.status(order), OrderStatus.paid)
        self.assertEqual(self.balance(), 0)

    # -- the cancel

    def test_cancel_returns_the_money_once_with_one_message(self):
        account = self.account()
        order = self.reserve(account)
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.status(order), OrderStatus.canceled)
        self.assertEqual(self.balance(), 80000)
        self.assertEqual(self.notice.call_count, 1)  # the balance notice
        self.bot.send_message.assert_not_called()  # the question is edited, not repeated
        self.assertIn("80,000", self.bot.edit_message_text.call_args.kwargs["text"])

    def test_a_service_the_job_just_turned_on_refunds_nothing(self):
        account = self.account()
        order = self.reserve(account)
        account.modified_at = datetime.utcnow()
        self.db.commit()
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.status(order), OrderStatus.paid)
        self.assertEqual(self.balance(), 0)

    def test_a_second_tap_refunds_nothing_and_sends_nothing(self):
        account = self.account()
        order = self.reserve(account)
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.bot.edit_message_text.reset_mock()
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.balance(), 80000)
        self.assertEqual(self.notice.call_count, 1)
        self.bot.send_message.assert_not_called()
        self.bot.edit_message_text.assert_not_called()  # the done text stays
        self.assertEqual(self.toasts()[-1], messages.CANCEL_RESERVE_GONE)

    def test_a_stale_button_after_the_reserve_started_is_refused(self):
        account = self.account(enable=True)
        order = self.reserve(account)
        self.db.query(Order).update({"status": OrderStatus.completed})
        self.db.commit()
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.balance(), 0)
        self.assertEqual(self.toasts()[-1], messages.CANCEL_RESERVE_GONE)

    def test_an_ended_service_says_the_reserve_is_about_to_start(self):
        account = self.account(enable=False)
        order = self.reserve(account)
        self.press(f"cancel_reserve:{account.id}")
        self.assertEqual(self.toasts()[-1], messages.CANCEL_RESERVE_STARTING)
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.toasts()[-1], messages.CANCEL_RESERVE_STARTING)
        self.assertEqual(self.status(order), OrderStatus.paid)
        self.assertEqual(self.balance(), 0)

    def test_the_account_is_read_again_at_the_confirmation(self):
        account = self.account(enable=True)
        order = self.reserve(account)
        self.press(f"cancel_reserve:{account.id}")  # the service ends meanwhile
        self.db.query(type(account)).update({"enable": False})
        self.db.commit()
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.status(order), OrderStatus.paid)

    def test_another_customers_reserve_is_refused(self):
        account = self.account(user_id=2)
        order = self.reserve(account, user_id=2)
        self.press(f"cancel_reserve:{account.id}")  # chat 111 is customer 1
        self.press(f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.status(order), OrderStatus.paid)
        self.assertEqual(self.balance(2), 0)
        self.assertEqual(self.balance(), 0)

    def test_an_order_that_is_not_the_reserve_of_that_service_is_refused(self):
        mine = self.account()
        other_service = self.account()
        self.reserve(mine)
        stranger = self.reserve(other_service)
        self.press(f"cancel_reserve_ok:{mine.id}:{stranger.id}")
        self.assertEqual(self.status(stranger), OrderStatus.paid)
        self.assertEqual(self.balance(), 0)

    def test_a_forged_button_changes_nothing(self):
        account = self.account()
        order = self.reserve(account)
        for data in (
            "cancel_reserve_ok:x:y",
            f"cancel_reserve_ok:{account.id}",
            f"cancel_reserve_ok:{account.id}:99999",
            "cancel_reserve:99999",
            "cancel_reserve:",
        ):
            with self.subTest(data=data):
                self.press(data)
        self.assertEqual(self.balance(), 0)
        self.assertEqual(self.status(order), OrderStatus.paid)

    def test_the_other_customer_cannot_use_the_button_either(self):
        account = self.account()
        order = self.reserve(account)
        self.press_as(OTHER, f"cancel_reserve_ok:{account.id}:{order.id}")
        self.assertEqual(self.status(order), OrderStatus.paid)


if __name__ == "__main__":
    unittest.main()
