"""Discount codes in the Telegram bot: saving, confirmation, paying, typing."""

import contextlib
import importlib
import itertools
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from telebot.apihelper import ApiTelegramException

import src.telegram
from src.commerce.models import Order, PaymentAccount
from src.discount.models import DiscountSavedCode, DiscountUse
from src.discount.schemas import DiscountReason
from src.telegram import utils
from src.telegram.user import captions, discount_messages, purchase
from src.topup import flow
from tests.discount_db import DiscountTestCase

HANDLERS = [
    "src.telegram.topup.handlers",
    "src.telegram.user.discount_handlers",
    "src.telegram.user.user_handlers",
]
_buttons = itertools.count(1000)  # confirmation messages are used once per process


def load_handlers():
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


def api_error(description):
    return ApiTelegramException(
        "editMessageText",
        MagicMock(),
        {"error_code": 400, "description": description},
    )


class BotCase(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.bot, self.filters, (self.topup, self.discount, self.user) = load_handlers()
        for target, value in (
            (utils, "GetDB"),
            (self.topup, "GetDB"),
        ):
            patcher = patch.object(
                target, value, lambda: contextlib.nullcontext(self.db)
            )
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(utils, "bot", self.bot)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.channel = patch.object(utils, "check_channel", return_value=True)
        self.check_channel = self.channel.start()
        self.addCleanup(self.channel.stop)
        purchase._misses.clear()
        self.customer = self.make_user(balance=1_000_000)
        self.chat = self.customer.telegram_chat_id
        self.service = self.make_service(price=500_000)
        self.db.commit()

    # -- helpers
    def save(self, offer=None, text="SAVE20", **offer_fields):
        offer = offer or self.make_offer(**offer_fields)
        code = self.make_code(offer, text)
        self.db.add(DiscountSavedCode(user_id=self.customer.id, code_id=code.id))
        self.db.commit()
        return offer, code

    def message(self, text, chat=None):
        chat = chat or self.chat
        return SimpleNamespace(
            text=text,
            message_id=next(_buttons),
            chat=SimpleNamespace(id=chat),
            from_user=SimpleNamespace(id=chat),
        )

    def call(self, data, message_id=None):
        return SimpleNamespace(
            id="c",
            data=data,
            from_user=SimpleNamespace(id=self.chat, username="u"),
            message=SimpleNamespace(
                id=1,
                message_id=message_id or next(_buttons),
                chat=SimpleNamespace(id=self.chat),
                content_type="text",
            ),
        )

    def press_buy(self, shown=None, account=0):
        data = f"buy_service_step_2:{self.service.id}:{account}"
        if shown is not None:
            data += f":{shown}"
        call = self.call(data)
        with patch.object(
            utils,
            "add_or_get_user",
            return_value=SimpleNamespace(balance_readable="1,000", id=self.customer.id),
        ):
            self.user.buy_service_step_2(call)
        return call

    def edited(self):
        return self.bot.edit_message_text.call_args.kwargs

    def balance(self):
        self.db.expire_all()
        return self.db.get(type(self.customer), self.customer.id).balance

    def saved_row(self):
        self.db.expire_all()
        return self.db.get(DiscountSavedCode, self.customer.id)

    def confirm_amount(self, markup):
        for row in markup.keyboard:
            for button in row:
                if button.callback_data.startswith("buy_service_step_2:"):
                    return int(button.callback_data.split(":")[3])


class CodeFromStartTest(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(purchase.code_from_start("/start c_SAVE20"), "SAVE20")
        self.assertEqual(purchase.code_from_start("/start c_A_B1"), "A_B1")
        for text in ("/start 12", "/start", "/start c_", "hello", "", None):
            self.assertIsNone(purchase.code_from_start(text), text)

    def test_every_reason_has_a_text(self):
        self.assertEqual(set(discount_messages.REASONS), set(DiscountReason))


class ConfirmationTest(BotCase):
    def test_button_amount_equals_the_you_pay_line(self):
        self.save()
        text, markup = purchase.confirmation(self.chat, self.service, 0)
        self.assertIn("400,000", text)
        self.assertEqual(self.confirm_amount(markup), 400_000)

    def test_refused_code_shows_full_price_and_the_reason(self):
        offer, _ = self.save()
        offer.ends_at = datetime.utcnow() - timedelta(days=1)
        self.db.commit()
        text, markup = purchase.confirmation(self.chat, self.service, 0)
        self.assertIn(discount_messages.REASONS[DiscountReason.ended], text)
        self.assertEqual(self.confirm_amount(markup), 500_000)

    def test_no_code_button_and_free_service(self):
        text, markup = purchase.confirmation(self.chat, self.service, 0)
        data = [b.callback_data for row in markup.keyboard for b in row]
        self.assertIn(f"dc:enter:{self.service.id}:0", data)
        free = self.make_service(price=0)
        _, markup = purchase.confirmation(self.chat, free, 0)
        data = [b.callback_data for row in markup.keyboard for b in row]
        self.assertFalse([d for d in data if d.startswith("dc:")])

    def test_channel_reason_adds_a_join_button(self):
        self.save(channel="mychannel")
        self.check_channel.return_value = False
        _, markup = purchase.confirmation(self.chat, self.service, 0)
        urls = [b.url for row in markup.keyboard for b in row if b.url]
        self.assertEqual(urls, ["https://t.me/mychannel"])


class GuessLimitTest(BotCase):
    def miss(self, n, chat=None):
        for i in range(n):
            ok, text = purchase.try_save(chat or self.chat, f"WRONG{i}")
            self.assertFalse(ok)
            self.assertNotIn(discount_messages.TOO_MANY_TRIES, text)

    def blocked(self, text, chat=None):
        with patch.object(purchase.discount_service, "save_code") as lookup:
            ok, answer = purchase.try_save(chat or self.chat, text)
        return ok, answer, lookup.called

    def test_the_eleventh_different_wrong_code_is_refused_without_a_lookup(self):
        self.miss(10)
        ok, answer, looked = self.blocked("WRONG10")
        self.assertEqual(
            (ok, answer, looked), (False, discount_messages.TOO_MANY_TRIES, False)
        )

    def test_a_valid_code_is_refused_too_while_blocked(self):
        self.make_code(self.make_offer(), "REAL20")
        self.db.commit()
        self.miss(10)
        ok, answer, looked = self.blocked("REAL20")
        self.assertEqual(
            (ok, answer, looked), (False, discount_messages.TOO_MANY_TRIES, False)
        )
        self.assertIsNone(self.saved_row())

    def test_the_same_wrong_code_repeated_does_not_block(self):
        for _ in range(20):
            purchase.try_save(self.chat, "wrong")
            purchase.try_save(self.chat, " WRONG ")
        self.make_code(self.make_offer(), "REAL20")
        self.db.commit()
        self.assertTrue(purchase.try_save(self.chat, "REAL20")[0])

    def test_other_refusals_and_successes_do_not_count(self):
        offer = self.make_offer(active=False)
        self.make_code(offer, "PAUSED20")
        good = self.make_code(self.make_offer(), "GOOD20")
        self.db.commit()
        for _ in range(15):
            self.assertFalse(purchase.try_save(self.chat, "PAUSED20")[0])
            self.assertTrue(purchase.try_save(self.chat, "GOOD20")[0])
        self.assertEqual(purchase._misses, {})
        self.assertIsNotNone(good)

    def test_another_chat_is_unaffected(self):
        self.miss(10)
        other = self.make_user()
        self.make_code(self.make_offer(), "REAL20")
        self.db.commit()
        self.assertTrue(purchase.try_save(other.telegram_chat_id, "REAL20")[0])

    def test_it_works_again_when_the_oldest_miss_is_ten_minutes_old(self):
        self.make_code(self.make_offer(), "REAL20")
        self.db.commit()
        start = 1_000_000.0
        with patch.object(purchase, "_now", return_value=start):
            self.miss(10)
            self.assertTrue(self.blocked("REAL20")[0] is False)
        with patch.object(purchase, "_now", return_value=start + 601):
            self.assertTrue(purchase.try_save(self.chat, "REAL20")[0])
        self.assertEqual(purchase._misses, {})

    def test_stored_texts_are_short_and_old_ones_dropped(self):
        purchase.try_save(self.chat, "x" * 5000)
        (stored,) = purchase._misses[self.chat]
        self.assertEqual(len(stored), purchase.MISS_TEXT_MAX)
        with patch.object(purchase, "_now", return_value=purchase._now() + 700):
            purchase._blocked(self.chat)
        self.assertNotIn(self.chat, purchase._misses)

    def test_a_full_table_drops_expired_chats_and_keeps_live_ones(self):
        now = purchase._now()
        live = {chat: {"WRONG": now} for chat in range(1, 10_001)}
        purchase._misses.update({**live, 99_999: {"OLD": now - 700}})
        self.assertFalse(purchase.try_save(self.chat, "NOPE1")[0])
        self.assertIn("NOPE1", purchase._misses[self.chat])
        self.assertIn(1, purchase._misses)
        self.assertNotIn(99_999, purchase._misses)

    def test_a_saved_code_still_buys_while_blocked(self):
        self.save()
        self.miss(10)
        self.assertTrue(self.blocked("X")[0] is False)
        self.press_buy(shown=400_000)
        self.assertEqual(self.balance(), 600_000)


class HtmlAndButtonTest(BotCase):
    def test_a_service_name_is_escaped_without_a_code(self):
        self.service.name = "<b>Pro & co"
        self.db.commit()
        text, _ = purchase.confirmation(self.chat, self.service, 0)
        self.assertIn("&lt;b&gt;Pro &amp; co", text)
        self.assertNotIn("<b>Pro", text)

    def test_a_superscript_digit_in_the_shown_amount_is_ignored(self):
        call = self.call(f"buy_service_step_2:{self.service.id}:0:²")
        with patch.object(
            utils,
            "add_or_get_user",
            return_value=SimpleNamespace(balance_readable="1", id=self.customer.id),
        ):
            self.user.buy_service_step_2(call)  # must not raise ValueError


class SaveFromLinkTest(BotCase):
    def message_with(self, text):
        return SimpleNamespace(
            text=text,
            from_user=SimpleNamespace(id=self.chat),
        )

    def filter(self, update):
        user = SimpleNamespace(force_join_channel=True, banned=False)
        with (
            patch.object(utils, "add_or_get_user", return_value=user),
            patch.object(self.user.config, "TELEGRAM_CHANNEL", "main"),
        ):
            self.bot.get_chat_member.return_value = SimpleNamespace(status="left")
            return self.user.IsSubscribedUser.check(update)

    def rows(self):
        self.db.expire_all()
        return self.db.query(DiscountSavedCode).count()

    def test_link_before_joining_saves_and_is_idempotent(self):
        self.make_code(self.make_offer(), "SAVE20")
        self.db.commit()
        update = self.message_with("/start c_SAVE20")
        # with real types.Message the isinstance check matters, so use one
        from telebot import types

        update = types.Message.de_json(
            {
                "message_id": 1,
                "date": 0,
                "chat": {"id": self.chat, "type": "private"},
                "from": {"id": self.chat, "is_bot": False, "first_name": "a"},
                "text": "/start c_SAVE20",
            }
        )
        self.assertFalse(self.filter(update))
        self.assertFalse(self.filter(update))
        self.assertEqual(self.rows(), 1)
        self.assertIsNotNone(self.saved_row())

    def test_use_button_saves_for_a_non_member(self):
        self.make_code(self.make_offer(), "SAVE20")
        self.db.commit()
        from telebot import types

        call = types.CallbackQuery(
            id="1",
            from_user=types.User(self.chat, False, "a"),
            data="dc:use:SAVE20",
            chat_instance="x",
            json_string="{}",
        )
        self.assertFalse(self.filter(call))
        self.assertEqual(self.rows(), 1)

    def test_a_save_error_never_stops_the_customer(self):
        update = self.message_with("/start c_SAVE20")
        user = SimpleNamespace(force_join_channel=False, banned=False)
        with (
            patch.object(utils, "add_or_get_user", return_value=user),
            patch.object(purchase, "save_code_for", side_effect=RuntimeError("db")),
        ):
            self.assertTrue(self.user.IsSubscribedUser.check(update))

    def test_referral_skips_code_links(self):
        with patch.object(utils, "get_user") as get_user:
            self.assertIsNone(
                self.user.IsSubscribedUser.get_referral_user("/start c_12")
            )
            get_user.assert_not_called()

    def test_welcome_sends_the_code_as_separate_html(self):
        self.make_code(self.make_offer(), "A_B1")
        self.db.commit()
        self.user.send_welcome(self.message("/start c_A_B1"))
        calls = self.bot.send_message.call_args_list
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0].kwargs["parse_mode"], "markdown")
        self.assertNotIn("A_B1", calls[0].kwargs["text"])
        self.assertEqual(calls[1].kwargs["parse_mode"], "html")
        self.assertIn("A_B1", calls[1].kwargs["text"])

    def test_a_bad_link_code_says_why(self):
        self.user.send_welcome(self.message("/start c_NOPE1"))
        text = self.bot.send_message.call_args_list[1].kwargs["text"]
        self.assertIn(discount_messages.REASONS[DiscountReason.not_found], text)


class TypingTest(BotCase):
    def start_typing(self):
        self.discount.enter_code(self.call(f"dc:enter:{self.service.id}:0"))

    def step(self):
        self.db.expire_all()
        row = flow.get_step(self.db, self.chat, "customer")
        return row.step if row else None

    def waiting(self, text):
        return self.filters["code_typed"]["func"](self.message(text))

    def test_enter_sets_the_step_and_clears_an_old_one(self):
        flow.set_step(self.db, self.chat, "customer", "ENTER_AMOUNT", {"amount": 5})
        self.start_typing()
        self.assertEqual(self.step(), "ENTER_DISCOUNT_CODE")
        row = flow.get_step(self.db, self.chat, "customer")
        self.assertNotIn("amount", row.payload)

    def test_menu_captions_start_and_cancel_are_not_codes(self):
        self.start_typing()
        self.assertTrue(self.waiting("SAVE20"))
        for text in (
            captions.PAYMENT,
            captions.BUY_OR_RECHARGE_SERVICE,
            captions.GET_TEST_SERVICE,
            captions.MY_SERVICES,
            captions.PRICE_LIST,
            captions.MY_PROFILE,
            captions.HELP,
            captions.SUPPORT,
            captions.OLD_MY_SERVICES,
            captions.OLD_PRICE_LIST,
            captions.OLD_SUPPORT,
            "/start c_SAVE20",
            "انصراف",
        ):
            self.assertFalse(self.waiting(text), text)

    def test_not_waiting_without_the_step(self):
        self.assertFalse(self.waiting("SAVE20"))

    def test_a_good_code_clears_the_step_and_shows_the_confirmation(self):
        self.make_code(self.make_offer(), "SAVE20")
        self.db.commit()
        self.start_typing()
        self.discount.code_typed(self.message("save20"))
        self.assertIsNone(self.step())
        kwargs = self.bot.send_message.call_args.kwargs
        self.assertIn("400,000", kwargs["text"])

    def test_a_bad_code_says_why_and_keeps_waiting(self):
        self.start_typing()
        self.discount.code_typed(self.message("NOPE1"))
        self.assertEqual(self.step(), "ENTER_DISCOUNT_CODE")
        text = self.bot.send_message.call_args.kwargs["text"]
        self.assertIn(discount_messages.REASONS[DiscountReason.not_found], text)

    def test_renaming_a_service_clears_the_step(self):
        self.start_typing()
        with patch.object(utils, "get_own_account", return_value=SimpleNamespace(id=1)):
            self.user.change_service_name(self.call("change_service_name:1"))
        self.assertEqual(self.step(), purchase.RENAME_STEP)  # no longer the code step

    def test_cancel_has_its_own_text(self):
        self.start_typing()
        self.topup.messenger = MagicMock()
        self.topup.topup_cancel(self.message("انصراف"))
        self.assertIsNone(self.step())
        sent = self.topup.messenger.send_text
        # the neutral text, not the top-up one
        self.assertIn(discount_messages.CODE_CANCELLED, str(sent.call_args))

    def test_start_is_not_a_topup_amount_or_receipt(self):
        flow.set_step(self.db, self.chat, "customer", "ENTER_AMOUNT")
        self.assertFalse(
            self.filters["topup_amount"]["func"](self.message("/start c_SAVE20"))
        )
        flow.set_step(self.db, self.chat, "customer", "UPLOAD_RECEIPT")
        self.assertFalse(
            self.filters["topup_receipt_reprompt"]["func"](
                self.message("/start c_SAVE20")
            )
        )

    def test_a_topup_keeps_the_saved_code(self):
        self.save()
        self.db.add(PaymentAccount(id=7, bonus_threshold=500_000, bonus_percent=10))
        self.db.commit()
        flow.set_step(self.db, self.chat, "customer", "ENTER_AMOUNT", {"account_id": 7})
        self.topup.messenger = MagicMock()
        self.topup.messenger.download_receipt.return_value = b"x"
        self.topup.post_admin_card = MagicMock()
        with (
            patch.object(
                utils,
                "get_available_payment_accounts",
                return_value=[self.db.get(PaymentAccount, 7)],
            ),
            patch.object(
                utils,
                "add_or_get_user",
                return_value=SimpleNamespace(id=self.customer.id, banned=False),
            ),
        ):  # the amount step re-reads the account
            self.topup.topup_amount(self.message("100000"))
        photo = SimpleNamespace(
            photo=[SimpleNamespace(file_id="p1")],
            document=None,
            chat=SimpleNamespace(id=self.chat),
        )
        photo.from_user = SimpleNamespace(id=self.chat)
        with patch.object(
            utils, "add_or_get_user", return_value=SimpleNamespace(id=self.customer.id)
        ):
            self.topup.topup_receipt(photo)
        self.topup.post_admin_card.assert_called_once()
        self.assertIsNotNone(self.saved_row())


class PayTest(BotCase):
    def test_pay_with_a_code_uses_it(self):
        self.save()
        self.press_buy(shown=400_000)
        self.assertEqual(self.balance(), 600_000)
        self.assertEqual(self.db.query(DiscountUse).count(), 1)
        self.assertIsNone(self.saved_row())
        self.assertIn("100,000", self.edited()["text"])

    def test_a_failing_saved_amount_lookup_keeps_the_final_message(self):
        self.save()
        with patch.object(purchase, "DiscountUse", object()):  # the query raises
            self.press_buy(shown=400_000)
        self.assertEqual(self.balance(), 600_000)
        self.assertIn("سفارش شما", self.edited()["text"])
        self.bot.answer_callback_query.assert_called()

    def test_code_ends_before_payment_balance_unchanged_and_button_reusable(self):
        offer, _ = self.save()
        call = self.call(f"buy_service_step_2:{self.service.id}:0:400000")
        offer.ends_at = datetime.utcnow() - timedelta(days=1)
        self.db.commit()
        with patch.object(
            utils, "add_or_get_user", return_value=SimpleNamespace(balance_readable=0)
        ):
            self.user.buy_service_step_2(call)
        self.assertEqual(self.balance(), 1_000_000)
        kwargs = self.edited()
        self.assertIn(discount_messages.PRICE_CHANGED, kwargs["text"])
        self.assertEqual(self.confirm_amount(kwargs["reply_markup"]), 500_000)
        # the same message can be used again with the new amount
        again = self.call(
            f"buy_service_step_2:{self.service.id}:0:500000",
            message_id=call.message.message_id,
        )
        with patch.object(
            utils, "add_or_get_user", return_value=SimpleNamespace(balance_readable=0)
        ):
            self.user.buy_service_step_2(again)
        self.assertEqual(self.balance(), 500_000)

    def test_full_price_confirmation_buys_and_keeps_an_unusable_code(self):
        offer, _ = self.save()
        offer.ends_at = datetime.utcnow() - timedelta(days=1)
        self.db.commit()
        self.press_buy(shown=500_000)
        self.assertEqual(self.balance(), 500_000)
        self.assertEqual(self.db.query(DiscountUse).count(), 0)
        self.assertIsNotNone(self.saved_row())

    def test_unknown_channel_still_buys_at_full_price(self):
        self.save(channel="mychannel")
        self.check_channel.return_value = None
        self.press_buy(shown=500_000)
        self.assertEqual(self.balance(), 500_000)

    def test_old_button_ignores_the_code(self):
        self.save()
        self.press_buy(shown=None)
        self.assertEqual(self.balance(), 500_000)
        self.assertEqual(self.db.query(DiscountUse).count(), 0)
        self.assertIsNotNone(self.saved_row())

    def test_free_test_path_never_uses_a_saved_code(self):
        self.save()
        free = self.make_service(price=300_000)
        self.db.commit()
        order = utils.place_paid_order(self.chat, 0, free.id)
        self.assertEqual(order.total_discount_amount, 0)
        self.assertEqual(self.db.query(DiscountUse).count(), 0)

    def test_not_enough_balance_shows_the_amount_from_a_fresh_quote(self):
        self.customer.balance = 100_000
        self.save(max_uses=5, ends_at=datetime.utcnow() + timedelta(days=3))
        self.press_buy(shown=400_000)
        text = self.edited()["text"]
        self.assertIn("300,000", text)  # 400,000 - 100,000
        self.assertIn("SAVE20", text)
        self.assertIn(
            utils.get_jalali_datetime(
                (datetime.utcnow() + timedelta(days=3))
                .replace(tzinfo=timezone.utc)
                .timestamp()
            )[:10],
            text,
        )
        self.assertEqual(self.balance(), 100_000)
        self.assertIsNotNone(self.saved_row())

    def test_not_enough_balance_old_button_keeps_todays_message(self):
        self.customer.balance = 100_000
        self.save()
        self.press_buy(shown=None)
        text = self.edited()["text"]
        self.assertNotIn("SAVE20", text)
        self.assertIn("100,000", text)  # the real balance, not the button's
        self.assertIn("400,000", text)  # missing: the full price, no code

    def test_not_enough_balance_without_a_code_keeps_todays_message(self):
        self.customer.balance = 100_000
        self.db.commit()
        self.press_buy(shown=500_000)
        self.assertNotIn("dc", self.edited()["text"])


class CallbackTest(BotCase):
    def test_remove_twice_still_answers_the_callback(self):
        self.save()
        self.discount.remove_code(self.call(f"dc:remove:{self.service.id}:0"))
        self.assertIsNone(self.saved_row())
        self.bot.edit_message_text.side_effect = api_error(
            "Bad Request: message is not modified"
        )
        self.bot.answer_callback_query.reset_mock()
        self.discount.remove_code(self.call(f"dc:remove:{self.service.id}:0"))
        self.bot.answer_callback_query.assert_called_once()

    def test_forged_service_is_ignored(self):
        self.discount.enter_code(self.call("dc:enter:99999:0"))
        self.discount.enter_code(self.call("dc:enter:abc:x"))
        self.assertIsNone(flow.get_step(self.db, self.chat, "customer"))
        self.assertEqual(self.bot.answer_callback_query.call_count, 2)

    def test_use_button_saves_and_offers_to_buy(self):
        self.make_code(self.make_offer(), "A_B1")
        self.db.commit()
        self.discount.use_code(self.call("dc:use:A_B1"))
        self.assertIsNotNone(self.saved_row())
        self.assertEqual(self.bot.send_message.call_args.kwargs["parse_mode"], "html")

    def test_main_menu_reminds_of_a_saved_code(self):
        self.save()
        self.user.main_menu(self.call("main_menu:"))
        texts = [c.kwargs["text"] for c in self.bot.send_message.call_args_list]
        self.assertEqual(len(texts), 2)
        self.assertIn("SAVE20", texts[1])

    def test_step_1_survives_an_unknown_service(self):
        self.user.buy_service_step_1(self.call("buy_service_step_1:99999:0"))
        self.bot.answer_callback_query.assert_called_once()


class RenewButtonTest(BotCase):
    def setUp(self):
        super().setUp()
        from tests.auto_message_db import AutoMessageTestCase

        self._maker = AutoMessageTestCase.make_account
        self._seq = 0
        self.account = self.mine()

    def mine(self, user=None, email=None):
        self._seq += 1
        return self._maker(
            self,
            user or self.customer,
            datetime.now() + timedelta(days=3),
            email=email,
        )

    def renew(self, data):
        self.bot.send_message.reset_mock()
        self.discount.renew_with_code(self.call(data))
        self.bot.answer_callback_query.assert_called()
        return self.bot.send_message.call_args.kwargs

    def buttons(self, sent):
        return [b.callback_data for row in sent["reply_markup"].keyboard for b in row]

    def test_saves_the_code_and_offers_that_account_to_renew(self):
        self.make_code(self.make_offer(), "A_B1")
        self.db.commit()
        sent = self.renew(f"dc:renew:{self.account.id}:A_B1")
        self.assertIsNotNone(self.saved_row())
        self.assertEqual(self.buttons(sent), [f"recharge_service_1:{self.account.id}"])

    def test_a_refused_code_shows_why_and_still_offers_renewal(self):
        sent = self.renew(f"dc:renew:{self.account.id}:NOPE")
        self.assertIsNone(self.saved_row())
        self.assertIn(discount_messages.REASONS[DiscountReason.not_found], sent["text"])
        self.assertEqual(self.buttons(sent), [f"recharge_service_1:{self.account.id}"])

    def test_a_gone_or_foreign_account_still_saves_the_code_with_the_buy_button(self):
        other = self.make_user()
        theirs = self.mine(other)
        test = self.mine(email="test_x")
        self.make_code(self.make_offer(), "A_B1")
        self.db.commit()
        for account_id in (theirs.id, test.id, 99999, "x", "-1", "9" * 400):
            with self.subTest(account=account_id):
                sent = self.renew(f"dc:renew:{account_id}:A_B1")
                self.assertEqual(self.buttons(sent), ["buy_service:"])
                self.assertIsNotNone(self.saved_row())
                self.db.query(DiscountSavedCode).delete()
                self.db.commit()

    def test_data_without_a_code_part_gets_the_buy_button(self):
        for data in ("dc:renew:", "dc:renew:5", "dc:renew"):
            with self.subTest(data=data):
                sent = self.renew(data)
                self.assertEqual(self.buttons(sent), ["buy_service:"])
                self.assertIsNone(self.saved_row())

    def test_a_deleted_account_then_a_purchase_uses_the_discount(self):
        self.save()
        gone = self.account.id
        self.db.query(type(self.account)).filter_by(id=gone).delete()
        self.db.commit()
        sent = self.renew(f"dc:renew:{gone}:SAVE20")
        self.assertEqual(self.buttons(sent), ["buy_service:"])
        self.press_buy(shown=400_000)
        self.assertEqual(self.db.query(DiscountUse).count(), 1)

    def test_a_long_or_colon_code_is_just_an_unknown_code(self):
        for code in ("A" * 500, "A:B:C", ""):
            with self.subTest(code=code):
                sent = self.renew(f"dc:renew:{self.account.id}:{code}")
                self.assertEqual(
                    self.buttons(sent), [f"recharge_service_1:{self.account.id}"]
                )
                self.assertIsNone(self.saved_row())

    def test_the_longest_callback_fits_telegram(self):
        data = f"dc:renew:{2 ** 31}:" + "A" * 8
        self.assertLessEqual(len(data.encode()), 64)

    def test_the_use_button_still_offers_buying(self):
        self.make_code(self.make_offer(), "A_B1")
        self.db.commit()
        self.discount.use_code(self.call("dc:use:A_B1"))
        self.assertEqual(
            self.buttons(self.bot.send_message.call_args.kwargs), ["buy_service:"]
        )

    def test_buying_from_that_button_renews_the_account_with_the_discount(self):
        self.save()
        self.press_buy(shown=400_000, account=self.account.id)
        order = self.db.query(Order).one()
        self.assertEqual(order.account_id, self.account.id)
        self.assertEqual(self.db.query(DiscountUse).count(), 1)


class CheckChannelTest(unittest.TestCase):
    def test_member_statuses(self):
        for status, expected in (
            ("member", True),
            ("administrator", True),
            ("creator", True),
            ("left", False),
            ("kicked", False),
        ):
            bot = MagicMock()
            bot.get_chat_member.return_value = SimpleNamespace(status=status)
            with patch.object(utils, "bot", bot):
                self.assertEqual(utils.check_channel("chan", 5), expected, status)

    def test_restricted_member(self):
        bot = MagicMock()
        for is_member in (True, False):
            bot.get_chat_member.return_value = SimpleNamespace(
                status="restricted", is_member=is_member
            )
            with patch.object(utils, "bot", bot):
                self.assertEqual(utils.check_channel("chan", 5), is_member)

    def test_an_error_gives_none(self):
        bot = MagicMock()
        bot.get_chat_member.side_effect = RuntimeError("down")
        with patch.object(utils, "bot", bot):
            self.assertIsNone(utils.check_channel("chan", 5))


if __name__ == "__main__":
    unittest.main()
