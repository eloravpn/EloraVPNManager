"""Phase 2A: the top-up half of phase 2 (journey review T-07..T-11, B-03).

Bot routing runs through real updates (BotCase); admin decisions through TopupAdmin
with fake messengers; the race cases hit the service directly.
"""

import contextlib
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import sessionmaker

from src.commerce.models import Payment, PaymentAccount
from src.commerce.schemas import PaymentStatus
from src.jobs import topup_jobs
from src.telegram import utils
from src.telegram.user import captions, purchase
from src.topup import admin as topup_admin, flow, messages, resume, service
from src.topup.bonus import parse_toman_amount
from src.users.models import User
from tests.admin_db import fixed_access
from tests.test_phase1_bot_conversation import CHAT, BotCase
from tests.test_topup_handlers import FakeMessenger
from tests.topup_db import make_engine


class ParserTest(unittest.TestCase):
    def test_table(self):
        table = [
            ("500000", 500_000),
            ("۵۰۰۰۰۰", 500_000),
            ("500,000", 500_000),
            ("۵۰۰ هزار تومان", 500_000),
            ("۵۰۰هزارتومان", 500_000),
            ("۵۰۰‌هزار‌تومن", 500_000),  # half-spaces
            ("۲ میلیون", 2_000_000),
            ("2 میلیون تومان", 2_000_000),
            ("۷۵ هزار", 75_000),
            ("۵۰۰ تومان", 500),
            ("999999999999", 999_999_999_999),
            ("۱۵۰ ریال", None),  # rial: never guessed
            ("۱.۵ میلیون", None),
            ("۱٫۵ میلیون", None),
            ("1,500 هزار", 1_500_000),
            ("۱٬۵۰۰ هزار تومان", 1_500_000),
            ("5,000", 5000),  # no unit: as before
            ("1,5 میلیون", None),  # a decimal comma is never a thousands mark
            ("۱٬۵ میلیون", None),
            ("۱،۵ میلیون", None),
            ("1 5 میلیون", None),
            ("1,50 هزار", None),
            ("1000000000000", None),  # 13 digits
            ("۱۰۰۰۰۰۰ میلیون", None),  # the limit applies to the result
            ("۵۰ هزار هزار", None),
            ("میلیون", None),
            ("هزار تومان ۵۰۰", None),
            ("پانصد هزار", None),
            ("0", None),
            ("0 میلیون", None),
            ("-5", None),
            ("", None),
        ]
        for text, expected in table:
            with self.subTest(text=text):
                self.assertEqual(parse_toman_amount(text), expected)


class ParserLimitTest(unittest.TestCase):
    def test_a_long_run_of_spaces_is_refused_at_once(self):
        self.assertIsNone(parse_toman_amount("1" + " " * 4000 + "x"))
        self.assertEqual(parse_toman_amount("۱٬۵۰۰ هزار تومان"), 1_500_000)


class Base(BotCase):
    def account(self, **fields):
        row = self.db.get(PaymentAccount, 5)
        for key, value in fields.items():
            setattr(row, key, value)
        self.db.commit()
        return row

    def offer(self, *accounts):
        patcher = patch.object(
            utils, "get_available_payment_accounts", lambda user_id: list(accounts)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def services(self, enabled=True):
        patcher = patch.object(
            utils,
            "get_service",
            lambda service_id: SimpleNamespace(
                id=service_id, enable=enabled, name="Gold"
            ),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def plan(self):
        row = flow.get_step(self.db, CHAT, "resume")
        return row.payload if row else None

    def open_request(self, user_id=1, amount=600_000):
        flow.set_step(self.db, CHAT, "customer", "UPLOAD_RECEIPT", {})
        return service.submit_topup(
            self.db,
            chat_id=CHAT,
            user_id=user_id,
            account_id=5,
            submitted_amount=amount,
            receipt_file_id="f",
            receipt_fingerprint="h",
        )


class StartFromPlanTest(Base):
    """B-03: tu:start behaves like the menu start and remembers the plan"""

    def test_start_opens_the_destination_step_and_remembers_the_plan(self):
        self.offer(self.account())
        self.services()
        self.press("tu:start:3:0")
        self.assertEqual(self.step(), "CHOOSE_DEST")
        self.assertEqual(self.plan(), {"service_id": 3, "account_id": 0})

    def test_start_for_a_renewal_needs_an_account_the_caller_owns(self):
        self.offer(self.account())
        self.services()
        with patch.object(utils, "get_own_account", return_value=None):
            self.press("tu:start:3:9")
        self.assertIsNone(self.plan())
        self.assertEqual(self.step(), "CHOOSE_DEST")  # a plain top-up still starts
        with patch.object(
            utils, "get_own_account", return_value=SimpleNamespace(id=9)
        ) as own:
            self.press("tu:start:3:9")
        self.assertEqual(self.plan(), {"service_id": 3, "account_id": 9})
        self.assertEqual(own.call_args.args[1], 9)

    def test_a_disabled_service_is_not_remembered(self):
        self.offer(self.account())
        self.services(enabled=False)
        self.press("tu:start:3:0")
        self.assertIsNone(self.plan())

    def test_forged_data_is_ignored_without_an_error(self):
        self.offer(self.account())
        self.services()
        for data in (
            "tu:start:",
            "tu:start:x:0",
            "tu:start:3",
            "tu:start:3:0:1",
            "tu:start:-3:0",
            "tu:start:३:0",
            "tu:start:" + "9" * 40 + ":0",
            "tu:start:3:\u0663",
        ):
            with self.subTest(data=data):
                self.press(data)
                self.assertIsNone(self.plan())
                self.assertIsNone(self.step())

    def test_the_menu_start_forgets_the_plan(self):
        self.offer(self.account())
        resume.remember(self.db, CHAT, 3, 0)
        self.send(captions.PAYMENT)
        self.assertIsNone(self.plan())
        self.assertEqual(self.step(), "CHOOSE_DEST")


class WaitingReceiptTest(Base):
    """The money may already be sent: starting again must not drop the receipt step."""

    STARTS = ("menu", "tu:start:3:0", "tu:dest:5")

    def setUp(self):
        super().setUp()
        self.offer(self.account())
        self.services()

    def start(self, how):
        self.send(captions.PAYMENT) if how == "menu" else self.press(how)

    def test_every_start_keeps_the_step_and_the_receipt_still_works(self):
        for how in self.STARTS:
            with self.subTest(how=how):
                self.db.query(Payment).delete()
                self.db.commit()
                self.bot.send_message.reset_mock()
                self.bot.answer_callback_query.reset_mock()
                self.start_step("UPLOAD_RECEIPT")
                expires_at = flow.get_step(self.db, CHAT, "customer").expires_at
                self.start(how)
                self.assertEqual(
                    self.texts(), [messages.RECEIPT_AWAITED.format(amount="600,000")]
                )
                if how != "menu":
                    self.bot.answer_callback_query.assert_called_once()
                self.assertEqual(self.step(), "UPLOAD_RECEIPT")
                row = flow.get_step(self.db, CHAT, "customer")
                self.assertEqual(row.expires_at, expires_at)  # not renewed
                self.send_photo()
                (payment,) = self.payments()
                self.assertEqual(
                    (payment.payment_account_id, payment.submitted_amount), (5, 600_000)
                )

    def test_a_step_cleared_while_the_amount_is_read_still_knows_its_account(self):
        account = self.account()

        def offered(user_id):  # another update clears the step at this moment
            flow.clear(self.db, CHAT, "customer")
            return [account]

        self.start_step("ENTER_AMOUNT", {"account_id": 5})
        with patch.object(utils, "get_available_payment_accounts", offered):
            self.send("600000")
        self.send_photo()
        (payment,) = self.payments()
        self.assertEqual(payment.payment_account_id, 5)

    def test_cancel_then_the_menu_starts_again(self):
        self.start_step("UPLOAD_RECEIPT")
        self.send(captions.PAYMENT)
        self.send("انصراف")
        self.assertIsNone(self.step())
        self.send(captions.PAYMENT)
        self.assertEqual(self.step(), "CHOOSE_DEST")

    def test_an_expired_receipt_step_does_not_block_a_new_start(self):
        for how, step in zip(
            self.STARTS, ("CHOOSE_DEST", "CHOOSE_DEST", "ENTER_AMOUNT")
        ):
            with self.subTest(how=how):
                self.start_step("UPLOAD_RECEIPT")
                row = flow.get_step(self.db, CHAT, "customer")
                row.expires_at = datetime(2020, 1, 1)
                self.db.commit()
                self.start(how)
                self.assertEqual(self.step(), step)

    def test_the_menu_keeps_the_plan_of_the_kept_topup(self):
        resume.remember(self.db, CHAT, 3, 0)
        self.start_step("UPLOAD_RECEIPT")
        self.send(captions.PAYMENT)
        self.assertEqual(self.plan(), {"service_id": 3, "account_id": 0})

    def test_a_plan_start_remembers_the_new_plan(self):
        resume.remember(self.db, CHAT, 2, 0)
        self.start_step("UPLOAD_RECEIPT")
        self.press("tu:start:3:0")
        self.assertEqual(self.plan(), {"service_id": 3, "account_id": 0})

    def test_a_request_under_review_is_shown_first_and_the_step_is_kept(self):
        payment = self.open_request()  # a receipt would be refused now
        self.start_step("UPLOAD_RECEIPT")
        self.send(captions.PAYMENT)
        buttons = self.sent()[-1][1]["reply_markup"].keyboard[0]
        self.assertEqual(buttons[0].callback_data, f"tu:cx:{payment.id}")
        self.assertEqual(self.step(), "UPLOAD_RECEIPT")


class ForgedDestTest(Base):
    def test_malformed_destination_data_is_ignored(self):
        self.offer(self.account())
        for data in ("tu:dest:", "tu:dest:x", "tu:dest:5:6"):
            self.press(data)
        self.assertIsNone(self.step())


class ContinuePurchaseTest(Base):
    def buy(self, data="tu:buy:3:0", **own):
        with patch.object(
            purchase, "confirmation", return_value=("CONFIRM", None)
        ) as confirm:
            with patch.object(
                utils, "get_own_account", return_value=own.get("account")
            ):
                self.press(data)
        return confirm

    def test_sends_a_new_confirmation_and_never_buys(self):
        self.services()
        confirm = self.buy()
        confirm.assert_called_once()
        self.assertEqual(confirm.call_args.args[0], CHAT)
        self.assertEqual(confirm.call_args.args[2], 0)
        text, kwargs = self.sent()[-1]
        self.assertEqual((text, kwargs["parse_mode"]), ("CONFIRM", "html"))
        self.bot.edit_message_text.assert_not_called()  # the approval receipt stays

    def test_a_renewal_needs_an_owned_account(self):
        self.services()
        confirm = self.buy("tu:buy:3:9", account=None)
        confirm.assert_not_called()
        self.assertEqual(self.texts(), [messages.PLAN_UNAVAILABLE])
        confirm = self.buy("tu:buy:3:9", account=SimpleNamespace(id=9))
        confirm.assert_called_once()

    def test_a_disabled_service_gets_a_clear_reply(self):
        self.services(enabled=False)
        confirm = self.buy()
        confirm.assert_not_called()
        self.assertEqual(self.texts(), [messages.PLAN_UNAVAILABLE])

    def test_forged_data_is_ignored(self):
        self.services()
        for data in (
            "tu:buy:",
            "tu:buy:a:b",
            "tu:buy:3",
            "tu:buy:3:0:0",
            "tu:buy:3:-1",
        ):
            with self.subTest(data=data):
                self.assertEqual(self.buy(data).call_count, 0)
        self.assertEqual(self.sent(), [])


class StepOrderTest(Base):
    """T-10, T-11, T-09: amount first, then the account details"""

    def pick(self, account):
        self.offer(account)
        flow.set_step(self.db, CHAT, "customer", "CHOOSE_DEST")
        self.press("tu:dest:5")

    def test_details_come_only_after_a_valid_amount(self):
        account = self.account(bank_name="Mellat", card_number="6037")
        self.pick(account)
        self.assertEqual(self.step(), "ENTER_AMOUNT")
        self.assertNotIn("6037", "".join(self.texts()))
        self.send("۵۰۰ هزار تومان")
        self.assertEqual(self.step(), "UPLOAD_RECEIPT")
        shown = self.texts()
        self.assertIn("6037", shown[-2])
        self.assertIn("500,000", shown[-1])  # the amount is repeated back
        self.assertIn("انصراف", shown[-1])  # and how to change it
        self.assertEqual(
            flow.get_step(self.db, CHAT, "customer").payload["amount"], 500_000
        )

    def test_a_bad_amount_shows_no_details(self):
        self.pick(self.account(card_number="6037"))
        self.send("۱.۵ میلیون")
        self.assertEqual(self.texts()[-1], messages.BAD_AMOUNT)
        self.assertNotIn("6037", "".join(self.texts()))

    def test_the_minimum_is_stated_and_enforced_and_equal_is_accepted(self):
        self.pick(self.account(min_payment_amount=100_000))
        self.assertIn("100,000", self.texts()[-1])
        self.send("99999")
        text, kwargs = self.sent()[-1]
        self.assertIn("100,000", text)
        self.assertIn("t.me/support_admin", text)  # the support contact
        self.assertEqual(self.step(), "ENTER_AMOUNT")  # still open
        self.send("100000")
        self.assertEqual(self.step(), "UPLOAD_RECEIPT")

    def test_null_and_zero_mean_no_minimum(self):
        for minimum in (None, 0):
            with self.subTest(minimum=minimum):
                self.bot.send_message.reset_mock()
                self.pick(self.account(min_payment_amount=minimum))
                self.assertNotIn("حداقل", self.texts()[-1])
                self.send("1")
                self.assertEqual(self.step(), "UPLOAD_RECEIPT")

    def test_the_account_is_checked_again_at_the_amount_step(self):
        self.pick(self.account())
        self.offer()  # switched off, or no longer offered to this customer
        self.send("500000")
        self.assertEqual(self.texts()[-1], messages.ACCOUNT_UNAVAILABLE)
        self.assertIsNone(self.step())

    def test_the_bonus_rule_is_mentioned_and_needs_more_than_the_threshold(self):
        self.pick(self.account(bonus_threshold=500_000, bonus_percent=15))
        self.assertIn("500,000", self.texts()[-1])
        self.assertIn("15", self.texts()[-1])
        self.assertIn("بیش از", self.texts()[-1])
        self.bot.send_message.reset_mock()
        self.pick(self.account(bonus_threshold=None, bonus_percent=None))
        self.assertNotIn("بونس", self.texts()[-1])

    def test_an_expired_step_is_not_read_as_an_amount(
        self,
    ):  # phase 1: the amount step is 15 minutes
        self.pick(self.account())
        late = datetime.utcnow() + timedelta(minutes=20)
        with patch.object(flow, "datetime", MagicMock(utcnow=lambda: late)):
            self.send("500000")
        self.assertNotEqual(self.step(), "UPLOAD_RECEIPT")


class ApprovedTextTest(unittest.TestCase):
    def payment(self, bonus, total=600_000, submitted=600_000):
        return SimpleNamespace(
            id=7, total=total, bonus_amount=bonus, submitted_amount=submitted
        )

    def test_no_bonus_line_when_there_is_none(self):
        for total, submitted in (
            (600_000, 600_000),
            (500_000, 600_000),
        ):  # approved, adjusted
            with self.subTest(total=total):
                text = service.approved_text(self.payment(0, total, submitted))
                self.assertNotIn("بونس", text)
                self.assertIn(f"{total:,}", text)

    def test_the_bonus_line_stays_when_there_is_one(self):
        for total, submitted in ((600_000, 600_000), (500_000, 600_000)):
            with self.subTest(total=total):
                text = service.approved_text(self.payment(90_000, total, submitted))
                self.assertIn("بونس: 90,000 تومان", text)
                self.assertIn(f"{total + 90_000:,}", text)


class OpenRequestTest(Base):
    """T-08"""

    def test_submitted_text_promises_no_time_but_a_message(self):
        flow.set_step(
            self.db,
            CHAT,
            "customer",
            "UPLOAD_RECEIPT",
            {"account_id": 5, "amount": 600_000},
        )
        self.send_photo()
        self.assertIn("ثابت نیست", self.texts()[0])
        self.assertIn("ارسال می‌شود", self.texts()[0])

    def test_topup_with_an_open_request_shows_it_with_a_cancel_button(self):
        payment = self.open_request()
        self.send(captions.PAYMENT)
        text, kwargs = self.sent()[-1]
        self.assertIn(f"{payment.id}", text)
        self.assertIn("600,000", text)
        self.assertRegex(text, r"\d{4}/\d{2}/\d{2} \d{2}:\d{2}")  # Jalali time
        buttons = kwargs["reply_markup"].keyboard[0]
        self.assertEqual(buttons[0].callback_data, f"tu:cx:{payment.id}")
        self.assertIsNone(self.step())

    def assert_only_the_open_request_is_shown(self, payment):
        ((text, kwargs),) = self.sent()
        self.assertIn(f"{payment.id}", text)
        buttons = kwargs["reply_markup"].keyboard[0]
        self.assertEqual(buttons[0].callback_data, f"tu:cx:{payment.id}")
        self.assertIsNone(self.step())

    def test_an_old_bank_button_shows_the_open_request(self):
        self.offer(self.account(card_number="6037"))
        payment = self.open_request()
        self.press("tu:dest:5")
        self.assert_only_the_open_request_is_shown(payment)
        self.bot.answer_callback_query.assert_called_once()

    def test_an_amount_sent_with_an_open_request_shows_it_and_no_bank_details(self):
        self.offer(self.account(card_number="6037"))
        payment = self.open_request()
        self.start_step("ENTER_AMOUNT", {"account_id": 5})
        self.send("500000")
        self.assert_only_the_open_request_is_shown(payment)

    def test_a_decided_request_does_not_block_an_old_bank_button(self):
        self.offer(self.account())
        payment = self.open_request()
        service.cancel_topup(self.db, payment_id=payment.id, user_id=1)
        self.press("tu:dest:5")
        self.assertEqual(self.step(), "ENTER_AMOUNT")

    def test_cancel_asks_first_and_warns_about_money_already_sent(self):
        payment = self.open_request()
        self.press(f"tu:cx:{payment.id}")
        text, kwargs = self.sent()[-1]
        self.assertIn("واریز کرده‌اید", text)
        self.assertEqual(self.db.get(Payment, payment.id).status, PaymentStatus.pending)
        self.press(f"tu:cn:{payment.id}")  # "no"
        self.assertEqual(self.db.get(Payment, payment.id).status, PaymentStatus.pending)

    def test_confirmed_cancel_cancels_tells_the_admin_once_and_kills_the_old_card(self):
        payment = self.open_request()
        self.topup.admin_messenger = MagicMock()
        self.press(f"tu:cy:{payment.id}")
        self.db.expire_all()
        row = self.db.get(Payment, payment.id)
        self.assertEqual(row.status, PaymentStatus.canceled)
        self.assertEqual(row.reject_reason, messages.CUSTOMER_CANCEL_REASON)
        self.assertEqual(
            self.texts()[-1], messages.CANCELLED_BY_CUSTOMER.format(id=payment.id)
        )
        self.topup.admin_messenger.send_text.assert_called_once()
        self.assertIn(
            f"#{payment.id}", self.topup.admin_messenger.send_text.call_args.args[1]
        )
        self.press(f"tu:cy:{payment.id}")  # a second tap: nothing more for the admin
        self.topup.admin_messenger.send_text.assert_called_once()
        with self.assertRaises(service.AlreadyProcessed):  # the admin's old card
            service.approve_topup(self.db, payment_id=payment.id, admin_id=999)
        self.assertEqual(self.db.get(User, 1).balance, 0)

    def test_cancel_after_the_admin_decided_shows_the_real_result(self):
        payment = self.open_request()
        service.approve_topup(self.db, payment_id=payment.id, admin_id=999)
        self.topup.admin_messenger = MagicMock()
        self.press(f"tu:cy:{payment.id}")
        self.assertIn("تأیید شده", self.texts()[-1])
        self.assertEqual(self.db.get(Payment, payment.id).status, PaymentStatus.paid)
        self.topup.admin_messenger.send_text.assert_not_called()

    def test_nobody_cancels_someone_elses_payment(self):
        self.db.add(User(id=2, telegram_chat_id=222, username="other_user", balance=0))
        self.db.commit()
        flow.set_step(self.db, 222, "customer", "UPLOAD_RECEIPT", {})
        theirs = service.submit_topup(
            self.db,
            chat_id=222,
            user_id=2,
            account_id=5,
            submitted_amount=1000,
            receipt_file_id="f",
            receipt_fingerprint="x",
        )
        self.press(f"tu:cy:{theirs.id}")  # the caller is user 1
        self.assertEqual(self.db.get(Payment, theirs.id).status, PaymentStatus.pending)
        self.assertEqual(self.texts()[-1], messages.NOT_FOUND)

    def test_forged_cancel_data_is_ignored(self):
        for data in ("tu:cx:", "tu:cy:x", "tu:cy:1:2", "tu:cn:-1"):
            with self.subTest(data=data):
                self.press(data)
        self.assertEqual(self.sent(), [])


class CancelRaceTest(unittest.TestCase):
    def setUp(self):
        engine = make_engine()
        self.addCleanup(engine.dispose)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)
        self.db.add_all(
            [
                User(id=1, telegram_chat_id=111, username="user_a", balance=0),
                User(id=2, telegram_chat_id=222, username="user_b", balance=0),
                PaymentAccount(id=5, bonus_threshold=500_000, bonus_percent=15),
            ]
        )
        self.db.commit()
        flow.set_step(self.db, 111, "customer", "UPLOAD_RECEIPT", {})
        self.payment = service.submit_topup(
            self.db,
            chat_id=111,
            user_id=1,
            account_id=5,
            submitted_amount=600_000,
            receipt_file_id="f",
            receipt_fingerprint="h",
        )

    def test_cancel_first_then_approve_credits_nothing(self):
        service.cancel_topup(self.db, payment_id=self.payment.id, user_id=1)
        with self.assertRaises(service.AlreadyProcessed):
            service.approve_topup(self.db, payment_id=self.payment.id, admin_id=9)
        self.assertEqual(self.db.get(User, 1).balance, 0)

    def test_approve_first_then_cancel_changes_nothing(self):
        service.approve_topup(self.db, payment_id=self.payment.id, admin_id=9)
        with self.assertRaises(service.AlreadyProcessed) as raised:
            service.cancel_topup(self.db, payment_id=self.payment.id, user_id=1)
        self.assertEqual(raised.exception.status, "PAID")
        self.db.expire_all()
        self.assertEqual(
            self.db.get(Payment, self.payment.id).status, PaymentStatus.paid
        )
        self.assertEqual(self.db.get(User, 1).balance, 690_000)  # once, with the bonus

    def test_the_claim_itself_names_the_owner(self):
        with self.assertRaises(service.NotFound):
            service.cancel_topup(self.db, payment_id=self.payment.id, user_id=2)
        with self.assertRaises(
            service.AlreadyProcessed
        ):  # bypassing the check still cannot claim it
            service.reject_topup(
                self.db, payment_id=self.payment.id, admin_id=None, user_id=2
            )
        self.assertEqual(
            self.db.get(Payment, self.payment.id).status, PaymentStatus.pending
        )


class Admin(unittest.TestCase):
    def setUp(self):
        engine = make_engine()
        self.addCleanup(engine.dispose)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)
        self.db.add_all(
            [
                User(id=1, telegram_chat_id=111, username="user_a", balance=0),
                PaymentAccount(id=5, bonus_threshold=500_000, bonus_percent=15),
            ]
        )
        self.db.commit()
        self.customer, self.admin_msg = FakeMessenger(), FakeMessenger()
        self.admin_msg.edit_text = lambda *a: None
        self.admin = topup_admin.TopupAdmin(
            lambda: contextlib.nullcontext(self.db),
            fixed_access([999]),
            self.customer,
            self.admin_msg,
        )
        self.payment = self.submit()

    def submit(self, amount=600_000):
        flow.set_step(self.db, 111, "customer", "UPLOAD_RECEIPT", {})
        return service.submit_topup(
            self.db,
            chat_id=111,
            user_id=1,
            account_id=5,
            submitted_amount=amount,
            receipt_file_id="f",
            receipt_fingerprint=f"h{amount}",
        )

    def status(self):
        self.db.expire_all()
        return self.db.get(Payment, self.payment.id).status

    def press(self, action, *extra, user=999):
        data = ":".join(["tu", action, str(self.payment.id), *map(str, extra)])
        return self.admin.handle_callback(
            user_id=user, chat_id=999, data=data, message_id=77
        )


class ContinueButtonTest(Admin):
    def test_approval_carries_the_continue_button(self):
        resume.remember(self.db, 111, 3, 9)
        self.press("a")
        chat, text, buttons = self.customer.sent[0]
        self.assertEqual(buttons[0][0].token, "tu:buy:3:9")

    def test_adjusted_approval_carries_it_too(self):
        resume.remember(self.db, 111, 3, 0)
        self.press("adj")
        self.admin.handle_adjust_input(
            999, "۵۰۰ هزار تومان", 999
        )  # same parser, with a preview
        self.assertIn("500,000", self.admin_msg.sent[-1][1])
        self.assertEqual(
            self.status(), PaymentStatus.pending
        )  # a preview, not a decision
        self.press("ok")
        self.assertEqual(self.customer.sent[0][2][0][0].token, "tu:buy:3:0")
        self.assertEqual(
            self.db.get(User, 1).balance, 500_000 + 0
        )  # equal to the threshold: no bonus

    def test_no_plan_no_button(self):
        self.press("a")
        self.assertIsNone(self.customer.sent[0][2])

    def test_the_message_is_still_sent_when_the_lookup_raises(self):
        resume.remember(self.db, 111, 3, 0)
        with patch.object(resume, "buttons", side_effect=RuntimeError("db hiccup")):
            self.press("a")
        self.assertEqual(self.status(), PaymentStatus.paid)  # the approval stands
        self.assertEqual(len(self.customer.sent), 1)
        self.assertIsNone(self.customer.sent[0][2])

    def test_adjust_rechecks_the_admin_on_the_text_input(self):
        self.press("adj")
        self.admin.handle_adjust_input(999, "500000", 777)
        self.assertEqual(self.admin_msg.sent[-1][1], messages.NOT_ADMIN)
        self.assertEqual(flow.get_step(self.db, 999, "admin").step, "ADJUST_AMOUNT")


class RejectReasonTest(Admin):
    def test_the_reject_button_only_opens_the_choices(self):
        self.press("r")
        self.assertEqual(self.status(), PaymentStatus.pending)
        self.assertEqual(self.customer.sent, [])
        tokens = [b.token for row in self.admin_msg.sent[-1][2] for b in row]
        n = len(messages.REJECT_PRESETS)
        self.assertEqual(tokens[:n], [f"tu:rp:{self.payment.id}:{i}" for i in range(n)])
        self.assertIn(f"tu:rw:{self.payment.id}", tokens)
        self.assertIn(f"tu:rn:{self.payment.id}", tokens)
        self.assertIn(f"tu:back:{self.payment.id}", tokens)
        self.assertTrue(all(len(t.encode()) < 64 for t in tokens))

    def test_back_to_a_missing_card_says_not_found(self):
        self.assertEqual(self.admin.back_to_card(999, 12345), messages.NOT_FOUND)

    def test_back_rejects_nothing(self):
        self.press("r")
        self.press("back")
        self.assertEqual(self.status(), PaymentStatus.pending)

    def test_a_preset_reaches_the_customer(self):
        self.press("rp", 1)
        self.assertEqual(self.status(), PaymentStatus.canceled)
        self.assertEqual(
            self.db.get(Payment, self.payment.id).reject_reason,
            messages.REJECT_PRESETS[1],
        )
        self.assertIn(messages.REJECT_PRESETS[1], self.customer.sent[0][1])

    def test_no_reason_sends_the_plain_message(self):
        self.press("rn")
        self.assertEqual(self.status(), PaymentStatus.canceled)
        self.assertNotIn("دلیل", self.customer.sent[0][1])

    def test_an_unknown_preset_index_changes_nothing(self):
        for extra in (99, -1):
            self.press("rp", extra)
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:rp:{self.payment.id}:x"
        )
        self.admin.handle_callback(user_id=999, chat_id=999, data="tu:rp")
        self.assertEqual(self.status(), PaymentStatus.pending)

    def test_every_choice_rechecks_the_admin(self):
        for action, extra in (("r", ()), ("rp", (0,)), ("rn", ()), ("rw", ())):
            self.assertEqual(self.press(action, *extra, user=777), messages.NOT_ADMIN)
        self.assertEqual(self.status(), PaymentStatus.pending)
        self.assertIsNone(flow.get_step(self.db, 999, "admin"))

    def test_typed_reason_is_stripped_limited_and_one_shot(self):
        self.press("rw")
        self.assertEqual(flow.get_step(self.db, 999, "admin").step, "REJECT_REASON")
        self.assertIn(f"#{self.payment.id}", self.admin_msg.sent[-1][1])
        self.admin.handle_reject_input(999, 999, "  " + "ک" * 400 + "  ")
        reason = self.db.get(Payment, self.payment.id).reject_reason
        self.assertEqual(reason, "ک" * 300)
        self.assertEqual(self.status(), PaymentStatus.canceled)
        self.assertIsNone(flow.get_step(self.db, 999, "admin"))
        self.admin.handle_reject_input(999, 999, "again")  # one shot: the step is gone
        self.assertEqual(len(self.customer.sent), 1)

    def test_empty_text_keeps_the_step_open_and_rejects_nothing(self):
        self.press("rw")
        self.admin.handle_reject_input(999, 999, "   ")
        self.assertEqual(self.status(), PaymentStatus.pending)
        self.assertEqual(flow.get_step(self.db, 999, "admin").step, "REJECT_REASON")

    def test_typed_text_from_a_non_admin_is_refused(self):
        self.press("rw")
        self.admin.handle_reject_input(777, 999, "nope")
        self.assertEqual(self.status(), PaymentStatus.pending)
        self.assertEqual(self.admin_msg.sent[-1][1], messages.NOT_ADMIN)

    def test_html_in_a_reason_is_not_interpreted(self):
        self.press("rw")
        self.admin.handle_reject_input(999, 999, "<b>x</b> & y")
        self.assertIn(
            "<b>x</b> & y", self.customer.sent[0][1]
        )  # sent as plain text, no parse mode

    def test_choosing_after_the_customer_cancelled_says_already_processed(self):
        self.press("r")
        service.cancel_topup(self.db, payment_id=self.payment.id, user_id=1)
        self.assertIn("رد شده", self.press("rp", 0))
        self.assertEqual(self.customer.sent, [])


class StaleReminderTest(unittest.TestCase):
    def setUp(self):
        engine = make_engine()
        self.addCleanup(engine.dispose)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)
        self.db.add_all(
            [
                User(id=i, telegram_chat_id=i, username=f"user_{i}", balance=0)
                for i in (1, 2, 3)
            ]
            + [PaymentAccount(id=5)]
        )
        self.db.commit()
        patcher = patch.object(
            topup_jobs, "GetDB", lambda: contextlib.nullcontext(self.db)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def pending(self, user_id, hours_ago):
        flow.set_step(self.db, user_id, "customer", "UPLOAD_RECEIPT", {})
        payment = service.submit_topup(
            self.db,
            chat_id=user_id,
            user_id=user_id,
            account_id=5,
            submitted_amount=1000,
            receipt_file_id="f",
            receipt_fingerprint=str(user_id),
        )
        payment.paid_at = datetime.utcnow() - timedelta(hours=hours_ago)
        self.db.commit()
        return payment

    def run_job(self):
        with patch.object(topup_jobs, "_send_to_admin") as send:
            topup_jobs.run_stale_topup_reminder()
        return send

    def test_nothing_is_sent_when_nothing_is_old(self):
        self.pending(1, 2)
        self.run_job().assert_not_called()

    def test_one_summary_with_the_count_and_the_oldest(self):
        oldest = self.pending(1, 10)
        self.pending(2, 4)
        self.pending(3, 1)
        send = self.run_job()
        send.assert_called_once()
        text = send.call_args.args[0]
        self.assertIn("2", text)
        self.assertIn(f"#{oldest.id}", text)
        self.assertIn("10", text)

    def test_decided_requests_are_not_counted(self):
        done = self.pending(1, 10)
        service.reject_topup(self.db, payment_id=done.id, admin_id=9)
        self.run_job().assert_not_called()

    def test_a_send_error_does_not_escape(self):
        self.pending(1, 10)
        with patch.object(
            topup_jobs, "_send_to_admin", side_effect=RuntimeError("blocked")
        ):
            topup_jobs.run_stale_topup_reminder()

    def test_it_is_scheduled_every_six_hours(self):
        job = [
            j
            for j in topup_jobs.scheduler.get_jobs()
            if j.func is topup_jobs.run_stale_topup_reminder
        ]
        self.assertEqual(len(job), 1)
        self.assertEqual(job[0].trigger.interval, timedelta(hours=6))


if __name__ == "__main__":
    unittest.main()
