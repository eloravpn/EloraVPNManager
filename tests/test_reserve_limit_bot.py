"""Bot side of the one-reserve rule: the account page and the purchase messages."""

import contextlib
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from src.accounts.models import Account
from src.commerce.exc import ReserveAlreadyExistsError
from src.commerce.models import Order, Service
from src.commerce.schemas import OrderStatus
from src.telegram import utils
from src.telegram.user import captions, messages
from tests.discount_db import DiscountTestCase, NOW
from tests.test_discount_bot import load_handlers


class ReserveBotCase(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.bot, _, modules = load_handlers()
        self.user = modules[2]  # user_handlers: the account page and purchases
        for target in (utils,):
            patcher = patch.object(
                target, "GetDB", lambda: contextlib.nullcontext(self.db)
            )
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(utils, "bot", self.bot)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.customer = self.make_user(balance=1_000_000)
        self.chat = self.customer.telegram_chat_id
        self.account = self.make_account(service_title="current-plan")
        self.db.commit()

    def make_account(self, service_title="plan", email="acc@x"):
        account = Account(
            user_id=self.customer.id,
            host_zone_id=1,
            uuid=f"00000000-0000-4000-8000-{self._seq:012d}",
            email=email,
            service_title=service_title,
            user_title="customer",
            enable=True,
            used_traffic=0,
            data_limit=10 * 1024**3,
            created_at=NOW,
            modified_at=NOW,
        )
        self.db.add(account)
        self.db.flush()
        return account

    def make_plan(self, name, duration):
        service = Service(
            name=name, duration=duration, data_limit=5 * 1024**3, price=0, enable=True
        )
        self.db.add(service)
        self.db.flush()
        return service

    def make_paid_order(self, account, service, created_at):
        order = Order(
            user_id=self.customer.id,
            host_zone_id=1,
            account_id=account.id,
            service_id=None if service is None else service.id,
            status=OrderStatus.paid,
            duration=30 if service is None else service.duration,
            data_limit=5 * 1024**3,
            total=0,
            total_discount_amount=0,
            created_at=created_at,
            modified_at=created_at,
        )
        self.db.add(order)
        self.db.flush()
        return order

    def call(self, data):
        return SimpleNamespace(
            id="c",
            data=data,
            from_user=SimpleNamespace(id=self.chat, username="u"),
            message=SimpleNamespace(
                id=1,
                message_id=7,
                chat=SimpleNamespace(id=self.chat),
                content_type="text",
            ),
        )

    def open_account_page(self, account):
        self.user.account_detail(self.call(f"account_detail:{account.id}"))
        return self.bot.edit_message_text.call_args.kwargs


class AccountPageReserveTest(ReserveBotCase):
    def test_account_detail_shows_the_reserve(self):
        plan = self.make_plan("reserve-plan-name", duration=30)
        self.make_paid_order(self.account, plan, datetime.utcnow())
        self.db.commit()

        text = self.open_account_page(self.account)["text"]

        self.assertIn("reserve-plan-name", text)
        self.assertIn("30", text)

    def test_account_detail_without_reserve_shows_prompt(self):
        text = self.open_account_page(self.account)["text"]

        self.assertIn(messages.NO_RESERVED_SERVICE, text)

    def test_unlimited_unnamed_account_has_no_english(self):
        self.account.data_limit = 0
        self.account.user_title = None
        self.account.expired_at = None
        self.db.commit()

        text = self.open_account_page(self.account)["text"]

        self.assertIn(captions.UNLIMITED, text)
        self.assertIn(captions.NO_NAME, text)
        for word in ("Unlimited", "None", "Bytes"):
            self.assertNotIn(word, text)


class SecondReserveTest(ReserveBotCase):
    def test_second_reserve_tap_shows_refusal(self):
        plan = self.make_plan("plan", duration=30)
        self.db.commit()
        call = self.call(f"buy_service_step_2:{plan.id}:{self.account.id}")

        with (
            patch.object(
                utils,
                "add_or_get_user",
                return_value=SimpleNamespace(
                    balance_readable="1,000", id=self.customer.id
                ),
            ),
            patch.object(
                utils,
                "place_paid_order_once",
                side_effect=ReserveAlreadyExistsError(1),
            ),
        ):
            self.user.buy_service_step_2(call)

        edit = self.bot.edit_message_text.call_args.kwargs
        self.assertEqual(edit["text"], messages.RESERVE_ALREADY_EXISTS)
        self.assertEqual(self.db.query(Order).count(), 0)

    def test_recharge_step_1_blocks_when_reserve_exists(self):
        plan = self.make_plan("plan", duration=30)
        self.make_paid_order(self.account, plan, datetime.utcnow())
        self.db.commit()

        self.user.recharge_service_1(self.call(f"recharge_service_1:{self.account.id}"))

        answer = self.bot.answer_callback_query.call_args.kwargs
        self.assertEqual(answer["text"], messages.RESERVE_ALREADY_EXISTS)
        self.assertTrue(answer["show_alert"])
        self.bot.reply_to.assert_not_called()


if __name__ == "__main__":
    import unittest

    unittest.main()
