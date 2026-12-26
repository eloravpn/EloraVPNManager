"""Bot buttons carry ids the sender controls: only the owner (or admin) may use them."""

import contextlib
import importlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import src.telegram
import src.users.models as user_models
from src.accounts.models import Account
from src.activity.models import ActivityLog
from src.commerce import router as commerce_router
from src.commerce.schemas import PaymentCreate
from src.database import Base
from src.telegram import utils
from tests.topup_db import make_engine

User = user_models.User

HANDLERS = [
    "src.telegram.user.user_handlers",
    "src.telegram.admin.admin_handlers",
    "src.telegram.topup.handlers",
    "src.telegram.admin.link_handlers",
]


def load_handlers():
    """Import the handler modules against a fake bot that keeps the functions."""
    bot = MagicMock()
    filters = {}

    def register(*args, **kwargs):
        def decorator(func):
            filters[func.__name__] = kwargs
            return func

        return decorator

    bot.message_handler.side_effect = register
    bot.callback_query_handler.side_effect = register

    modules = []
    with patch.object(src.telegram, "bot", bot):
        for name in HANDLERS:
            sys.modules.pop(name, None)
            modules.append(importlib.import_module(name))
            sys.modules.pop(name)
    return bot, filters, modules


class BotAccessTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(
            engine, tables=[User.__table__, Account.__table__, ActivityLog.__table__]
        )
        self.db = sessionmaker(bind=engine)()
        for uid in (1, 2):
            self.db.add(User(id=uid, telegram_chat_id=uid * 100, username=f"user{uid}"))
            self.db.add(
                Account(
                    id=uid * 10,
                    user_id=uid,
                    host_zone_id=1,
                    uuid=f"00000000-0000-4000-8000-{uid:012d}",
                    email=f"acc{uid}",
                    user_title="<a href='x'>t</a>",
                    data_limit=0,
                    used_traffic=0,
                    enable=True,
                )
            )
        self.db.commit()

        self.bot, self.filters, (self.user, _, self.topup, _) = load_handlers()
        patcher = patch.object(utils, "GetDB", lambda: contextlib.nullcontext(self.db))
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.db.close()

    def call(self, data, chat_id=100):
        return SimpleNamespace(
            id="c",
            data=data,
            from_user=SimpleNamespace(id=chat_id),
            message=SimpleNamespace(message_id=1, chat=SimpleNamespace(id=chat_id)),
        )

    def assert_nothing_sent(self):
        for method in ("send_message", "send_photo", "edit_message_text", "reply_to"):
            getattr(self.bot, method).assert_not_called()

    def test_another_users_account_gives_nothing(self):
        for handler, data in (
            (self.user.account_detail, "account_detail:20"),
            (self.user.account_qrcode, "qrcode:20"),
            (self.user.recharge_service_1, "recharge_service_1:20"),
            (self.user.change_service_name, "change_service_name:20"),
            (self.user.account_detail, "account_detail:999"),
            (self.user.account_qrcode, "qrcode:../20"),
        ):
            with self.subTest(data=data):
                handler(self.call(data))
                self.assert_nothing_sent()

    def test_owner_sees_the_account_with_an_escaped_title(self):
        with patch.object(utils, "get_reserved_order", return_value=None):
            self.user.account_detail(self.call("account_detail:10"))
        text = self.bot.edit_message_text.call_args.kwargs["text"]
        self.assertIn("00000000-0000-4000-8000-000000000001", text)
        self.assertIn("&lt;a href=", text)
        self.assertNotIn("<a href='x'>", text)

    # renaming someone else's service: tests/test_phase3_screens.py (RenameTest)

    def test_notification_buttons_are_admin_only(self):
        for name in ("approve_notification", "decline_notification"):
            self.assertIs(self.filters[name].get("is_admin"), True, name)

    def pick(self, account_id):
        db = sessionmaker(bind=make_engine())()
        self.addCleanup(db.close)
        with (
            patch.object(
                utils,
                "get_available_payment_accounts",
                return_value=[
                    SimpleNamespace(
                        id=5,
                        min_payment_amount=0,
                        bonus_threshold=None,
                        bonus_percent=None,
                    )
                ],
            ),
            patch.object(utils, "add_or_get_user", return_value=SimpleNamespace(id=1)),
            patch.object(self.topup, "GetDB", lambda: contextlib.nullcontext(db)),
            patch.object(self.topup.flow, "set_step") as set_step,
            patch.object(self.topup, "messenger") as messenger,
            patch.object(self.topup.messages, "account_details"),
        ):
            self.topup.topup_pick(self.call(f"tu:dest:{account_id}"))
        return set_step.called, bool(messenger.method_calls)

    def test_topup_accepts_only_offered_payment_accounts(self):
        self.assertEqual(self.pick(9), (False, False))
        self.assertEqual(self.pick(5), (True, True))


class BuyServiceTest(unittest.TestCase):
    def buy(self, service_id, test_allowed=True):
        bot, _, (user, _, _, _) = load_handlers()
        call = SimpleNamespace(
            id="c",
            data=f"buy_service_step_2:{service_id}:0",
            from_user=SimpleNamespace(id=100),
            message=SimpleNamespace(message_id=1, chat=SimpleNamespace(id=100)),
        )
        services = {1: True, 2: True, 3: False}
        with (
            patch.object(
                utils,
                "get_service",
                side_effect=lambda service_id: (
                    SimpleNamespace(enable=services[service_id])
                    if service_id in services
                    else None
                ),
            ),
            patch.object(
                utils, "allow_to_get_new_test_service", return_value=test_allowed
            ),
            patch.object(user.config, "TEST_SERVICE_ID", 2),
            patch.object(utils, "add_or_get_user"),
            patch.object(utils, "place_paid_order_once") as place,
        ):
            place.return_value = SimpleNamespace(id=5)
            user.buy_service_step_2(call)
        return place.called

    def test_only_enabled_services_and_no_repeat_free_test(self):
        self.assertTrue(self.buy(1))
        self.assertTrue(self.buy(2))
        self.assertFalse(self.buy(3))
        self.assertFalse(self.buy(9))
        self.assertFalse(self.buy(2, test_allowed=False))


class AddPaymentTest(unittest.TestCase):
    def test_order_of_another_user_is_refused(self):
        with (
            patch.object(
                commerce_router.user_service,
                "get_user",
                return_value=SimpleNamespace(id=1),
            ),
            patch.object(commerce_router, "commerce_service") as service,
        ):
            service.get_order.return_value = SimpleNamespace(id=7, user_id=2)
            with self.assertRaises(HTTPException) as ctx:
                commerce_router.add_payment(
                    PaymentCreate(user_id=1, order_id=7, total=1), db=None, admin=None
                )
            self.assertEqual(ctx.exception.status_code, 409)
            service.create_payment.assert_not_called()


if __name__ == "__main__":
    unittest.main()
