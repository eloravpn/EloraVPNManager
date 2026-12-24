"""Phase 2B: the purchase screens (journey review B-03, B-05, B-06)."""

import itertools
import re
import uuid
import unittest
from unittest.mock import patch

from src.accounts.models import Account
from src.commerce.exc import NoEnoughBalanceError
from src.commerce.models import Order, Service
from src.telegram import utils
from src.telegram.user import captions, discount_messages as dm, purchase
from src.topup import resume
from tests import test_discount_bot
from tests.test_discount_bot import BotCase

# discover may load test_discount_bot twice (as `tests.…` and top level); both count
# confirmation message ids from 1000 and a used id is refused, so keep mine apart
test_discount_bot._buttons = itertools.count(500_000)


def buttons(markup):
    return {b.callback_data: b.text for row in markup.keyboard for b in row}


class PurchaseCase(BotCase):
    def own_account(self, user=None, title="my phone"):
        user = user or self.customer
        account = Account(
            user_id=user.id,
            host_zone_id=1,
            uuid=str(uuid.uuid4()),
            email=f"{user.id}{title}@x",
            user_title=title,
            data_limit=0,
        )
        self.db.add(account)
        self.db.commit()
        return account

    def plan(self, **fields):
        for key, value in fields.items():
            setattr(self.service, key, value)
        self.db.commit()


class LowBalanceTest(PurchaseCase):
    def test_refusal_shows_plan_price_balance_and_missing_with_topup(self):
        self.plan(name="Gold", price=500_000)
        self.customer.balance = 100_000
        self.db.commit()
        self.press_buy(shown=500_000)
        text, markup = self.edited()["text"], self.edited().get("reply_markup")
        for expected in ("Gold", "500,000", "100,000", "400,000"):
            self.assertIn(expected, text)
        data = buttons(markup)
        self.assertIn(f"{resume.START_PREFIX}{self.service.id}:0", data)
        self.assertIn(f"buy_service_step_1:{self.service.id}:0", data)  # a way back

    def test_balance_and_quote_are_read_again(self):
        # the order is refused, but the balance was topped up to 450,000 meanwhile
        self.save()
        self.customer.balance = 450_000
        self.db.commit()
        with patch.object(
            utils, "place_paid_order", side_effect=NoEnoughBalanceError(1)
        ):
            self.press_buy(shown=400_000)
        text = self.edited()["text"]
        self.assertNotIn("افزایش دهید", text)
        self.assertIn(dm.BALANCE_CHANGED, text)  # confirmation again, no "missing 0"
        self.assertTrue(self.confirm_amount(self.edited()["reply_markup"]))

    def test_with_code_keeps_capacity_line_and_fresh_missing(self):
        self.customer.balance = 100_000
        self.save(max_uses=5)
        self.press_buy(shown=400_000)
        text = self.edited()["text"]
        self.assertIn("SAVE20", text)
        self.assertIn("300,000", text)
        self.assertIn(dm.LINE_LIMITED, text)

    def test_old_button_prices_without_the_code(self):
        self.customer.balance = 100_000
        self.save()
        self.press_buy(shown=None)
        text = self.edited()["text"]
        self.assertIn("500,000", text)
        self.assertIn("400,000", text)
        self.assertNotIn("SAVE20", text)

    def test_refused_button_is_usable_again(self):
        self.customer.balance = 100_000
        self.db.commit()
        call = self.press_buy(shown=500_000)
        self.customer.balance = 1_000_000
        self.db.commit()
        again = self.call(call.data, message_id=call.message.message_id)
        with patch.object(
            utils,
            "add_or_get_user",
            return_value=type("U", (), {"balance_readable": "1", "id": 1})(),
        ):
            self.user.buy_service_step_2(again)
        self.assertEqual(self.balance(), 500_000)


class DeletedAccountTest(PurchaseCase):
    def test_renewal_of_a_deleted_account_buys_nothing(self):
        account = self.own_account()
        account_id = account.id
        self.db.query(Account).filter(Account.id == account_id).delete()
        self.db.commit()
        self.press_buy(shown=500_000, account=account_id)
        self.assertEqual(self.balance(), 1_000_000)
        self.assertEqual(self.db.query(Order).count(), 0)

    def test_account_zero_still_buys_a_new_service(self):
        self.press_buy(shown=500_000, account=0)
        self.assertEqual(self.balance(), 500_000)
        self.assertEqual(self.db.query(Order).count(), 1)


class ConfirmationScreenTest(PurchaseCase):
    def test_shows_plan_details_balance_and_new_service(self):
        self.plan(name="Gold", duration=30, data_limit=50 * 1024**3, ip_limit=2)
        text, markup = purchase.confirmation(self.chat, self.service, 0)
        for expected in ("Gold", "30", "50.00 گیگابایت", "2", "1,000,000"):
            self.assertIn(expected, text)
        self.assertIn(dm.LINE_NEW, text)
        self.assertIn("buy_service_step_2", "".join(buttons(markup)))

    def test_zero_and_null_limits_say_unlimited(self):
        for limit in (0, None):
            self.plan(data_limit=limit, ip_limit=limit)
            text, _ = purchase.confirmation(self.chat, self.service, 0)
            self.assertEqual(text.count(captions.UNLIMITED), 2, limit)

    def test_renewal_names_the_own_service_escaped(self):
        account = self.own_account(title="<b>x</b>")
        text, _ = purchase.confirmation(self.chat, self.service, account.id)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", text)
        self.assertNotIn(dm.LINE_NEW, text)

    def test_forged_account_reveals_nothing(self):
        other = self.make_user()
        theirs = self.own_account(user=other, title="secret-title")
        self.db.commit()
        for forged in (theirs.id, 9999, -1):
            text, markup = purchase.confirmation(self.chat, self.service, forged)
            self.assertEqual(text, dm.ACCOUNT_REFUSED)
            self.assertFalse([d for d in buttons(markup) if "step_2" in d])

    def test_forged_account_from_the_code_flow_is_refused_too(self):
        theirs = self.own_account(user=self.make_user(), title="secret-title")
        text, _ = purchase.confirmation(self.chat, self.service, theirs.id, note="n")
        self.assertNotIn("secret-title", text)

    def test_plan_name_is_escaped(self):
        self.plan(name="<i>Gold</i>")
        text, _ = purchase.confirmation(self.chat, self.service, 0)
        self.assertIn("&lt;i&gt;Gold&lt;/i&gt;", text)
        self.assertNotIn("<i>", text)

    def test_low_balance_is_said_here_with_topup_and_code_button(self):
        self.customer.balance = 100_000
        self.db.commit()
        text, markup = purchase.confirmation(self.chat, self.service, 0)
        data = buttons(markup)
        self.assertIn("400,000", text)
        self.assertIn(f"{resume.START_PREFIX}{self.service.id}:0", data)
        self.assertFalse([d for d in data if d.startswith("buy_service_step_2")])
        self.assertIn(f"dc:enter:{self.service.id}:0", data)

    def test_code_and_no_code_texts_share_their_lines(self):
        plain, _ = purchase.confirmation(self.chat, self.service, 0)
        self.save()
        coded, _ = purchase.confirmation(self.chat, self.service, 0)
        keep = lambda t: [l for l in t.split("\n") if l.startswith(("📅", "📦", "📱"))]
        self.assertEqual(keep(plain), keep(coded))
        self.assertEqual(len(keep(plain)), 3)

    def test_step_1_with_malformed_data_does_not_raise(self):
        for data in (
            "buy_service_step_1:",
            "buy_service_step_1:x:y",
            "buy_service_step_1:1",
            "buy_service_step_1:1:-3",
            "buy_service_step_1:1:9" + "9" * 30,
        ):
            self.user.buy_service_step_1(self.call(data))
        self.bot.answer_callback_query.assert_called()

    def test_step_1_refuses_a_forged_account(self):
        theirs = self.own_account(user=self.make_user(), title="secret-title")
        call = self.call(f"buy_service_step_1:{self.service.id}:{theirs.id}")
        self.user.buy_service_step_1(call)
        self.assertNotIn("secret-title", str(self.bot.edit_message_text.call_args))


class PriceListTest(PurchaseCase):
    def press(self):
        message = self.message(captions.PRICE_LIST)
        self.user.price_list(message)
        return [c for c in self.bot.send_message.call_args_list]

    def test_lists_plans_with_old_price_struck_through_and_buy_button(self):
        self.plan(name="Gold", duration=30, price=500_000, discount=100_000, ip_limit=2)
        (sent,) = self.press()
        text = sent.args[1]
        for expected in ("Gold", "30", "<del>500,000</del> 400,000", "2"):
            self.assertIn(expected, text)
        self.assertEqual(
            buttons(sent.kwargs["reply_markup"]), {"buy_service:": dm.BTN_BUY}
        )

    def test_no_plans_gives_the_no_service_text(self):
        self.plan(enable=False)
        self.press()
        self.bot.reply_to.assert_called()
        self.assertIn("سرویسی", self.bot.reply_to.call_args.args[1])

    def test_many_long_plans_split_under_the_limit_without_a_cut_tag(self):
        for i in range(25):
            self.db.add(Service(name=f"<n{i}>" + "x" * 120, price=1000, enable=True))
        self.db.commit()
        sent = self.press()
        self.assertGreater(len(sent), 1)
        for call in sent:
            page = call.args[1]
            self.assertLessEqual(len(page), 4096)
            for tag in ("b", "del"):
                self.assertEqual(page.count(f"<{tag}>"), page.count(f"</{tag}>"))
            self.assertNotIn("<n", page)  # the name is escaped
        self.assertIsNone(sent[0].kwargs["reply_markup"])
        self.assertIsNotNone(sent[-1].kwargs["reply_markup"])
        self.assertLessEqual(sum(len(re.findall("✴️", c.args[1])) for c in sent), 20)


class HelpLinksTest(PurchaseCase):
    def test_sends_the_help_as_a_new_message_and_answers(self):
        call = self.call("help_links")
        with patch("src.config.IPHONE_HELP_POST_URL", "https://t.me/x/1"):
            self.user.help_links(call)
        sent = self.bot.send_message.call_args
        self.assertEqual(sent.args[0], self.chat)
        self.assertIsNotNone(sent.kwargs["reply_markup"])
        self.bot.answer_callback_query.assert_called_with(callback_query_id="c")
        self.assertEqual(self.filters["help_links"]["is_subscribed_user"], True)


if __name__ == "__main__":
    unittest.main()
