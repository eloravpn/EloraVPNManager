# tests/test_topup_fixes.py
import contextlib
import unittest
from types import SimpleNamespace

from sqlalchemy.orm import sessionmaker

from src.commerce.models import Payment, PaymentAccount
from src.commerce.schemas import PaymentStatus
from src.topup import admin as topup_admin, flow, messages, service
from src.users.models import User
from tests.admin_db import fixed_access
from tests.test_topup_handlers import FakeMessenger
from tests.topup_db import make_engine


class RecordingMessenger(FakeMessenger):
    def __init__(self):
        super().__init__()
        self.edits = []

    def edit_text(self, chat_id, message_id, text):
        self.edits.append((chat_id, message_id, text))


class BrokenMessenger(FakeMessenger):
    def send_text(self, chat_id, text, buttons=None):
        raise RuntimeError("telegram: bot was blocked by the user")


class TestCardAfterDecision(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=111, username="user_one", balance=0))
        self.db.add(
            PaymentAccount(
                id=5, bank_name="بانک ملی", bonus_threshold=500_000, bonus_percent=15
            )
        )
        self.db.commit()
        flow.set_step(
            self.db,
            111,
            "customer",
            "UPLOAD_RECEIPT",
            {"account_id": 5, "amount": 600_000},
        )
        self.payment = service.submit_topup(
            self.db,
            chat_id=111,
            user_id=1,
            account_id=5,
            submitted_amount=600_000,
            receipt_file_id="f",
            receipt_fingerprint="h1",
        )
        self.customer = RecordingMessenger()
        self.admin_msg = RecordingMessenger()
        self.admin = topup_admin.TopupAdmin(
            lambda: contextlib.nullcontext(self.db),
            fixed_access([999]),
            self.customer,
            self.admin_msg,
        )

    def tearDown(self):
        self.db.close()

    def test_approve_edits_card_and_removes_buttons(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:a:{self.payment.id}", message_id=77
        )
        self.assertEqual(len(self.admin_msg.edits), 1)
        chat_id, message_id, text = self.admin_msg.edits[0]
        self.assertEqual((chat_id, message_id), (999, 77))
        self.assertIn(messages.CARD_APPROVED, text)

    def test_reject_edits_card(self):
        # the reject button now only opens the reasons; a choice rejects
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:r:{self.payment.id}", message_id=77
        )
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:rn:{self.payment.id}", message_id=78
        )
        self.assertIn(messages.CARD_REJECTED, self.admin_msg.edits[-1][2])
        self.assertEqual({e[1] for e in self.admin_msg.edits}, {77, 78})

    def test_second_tap_is_reported_in_persian_not_english_status(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:a:{self.payment.id}", message_id=77
        )
        again = self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:a:{self.payment.id}", message_id=77
        )
        self.assertIn("تأیید شده", again)
        self.assertNotIn("PAID", again)

    def test_adjust_confirm_settles_card_and_preview(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:adj:{self.payment.id}", message_id=77
        )
        self.admin.handle_adjust_input(999, "520000")
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:ok:{self.payment.id}", message_id=88
        )
        edited = {message_id: text for _, message_id, text in self.admin_msg.edits}
        self.assertIn(messages.CARD_ADJUSTED, edited[77])
        self.assertEqual(edited[88], messages.CARD_ADJUSTED)

    def test_failed_customer_notice_does_not_raise_or_undo_approval(self):
        admin = topup_admin.TopupAdmin(
            lambda: contextlib.nullcontext(self.db),
            fixed_access([999]),
            BrokenMessenger(),
            self.admin_msg,
        )
        result = admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:a:{self.payment.id}", message_id=77
        )
        self.assertEqual(result, topup_admin.APPROVED_TOAST)
        self.db.expire_all()
        self.assertEqual(
            self.db.get(Payment, self.payment.id).status, PaymentStatus.paid
        )


class TestCustomerMessages(unittest.TestCase):
    def test_destination_label_is_bank_name_only(self):
        account = SimpleNamespace(bank_name="بانک ملی", card_number="6037991234567890")
        self.assertEqual(messages.destination_label(account), "بانک ملی")

    def test_destination_label_falls_back_when_bank_missing(self):
        self.assertEqual(
            messages.destination_label(SimpleNamespace(bank_name=None)), "مقصد"
        )

    def test_account_details_show_every_filled_field(self):
        account = SimpleNamespace(
            payment_notice="لطفاً مبلغ را واریز کنید",
            bank_name="بانک ملی",
            owner_name="علی",
            owner_family="احمدی",
            card_number="6037991234567890",
            account_number="1234567890",
            shaba="IR123456789012345678901234",
        )
        text = messages.account_details(account)
        for value in (
            "لطفاً مبلغ را واریز کنید",
            "بانک ملی",
            "علی احمدی",
            "6037991234567890",
            "1234567890",
            "IR123456789012345678901234",
        ):
            self.assertIn(value, text)

    def test_card_account_and_shaba_are_tap_to_copy(self):
        account = SimpleNamespace(
            payment_notice=None,
            bank_name="بانک ملی",
            owner_name=None,
            owner_family=None,
            card_number="6037991234567890",
            account_number="1234567890",
            shaba="IR123456789012345678901234",
        )
        text = messages.account_details(account)
        self.assertIn("<code>6037991234567890</code>", text)
        self.assertIn("<code>1234567890</code>", text)
        self.assertIn("<code>IR123456789012345678901234</code>", text)

    def test_user_text_is_html_escaped(self):
        account = SimpleNamespace(
            payment_notice="مبلغ <b>را</b> & واریز کنید",
            bank_name="بانک <ملت>",
            owner_name=None,
            owner_family=None,
            card_number="6104338812345678",
            account_number=None,
            shaba=None,
        )
        text = messages.account_details(account)
        self.assertIn("مبلغ &lt;b&gt;را&lt;/b&gt; &amp; واریز کنید", text)
        self.assertIn("بانک &lt;ملت&gt;", text)
        self.assertNotIn("<b>را</b>", text)

    def test_account_details_skip_empty_fields(self):
        account = SimpleNamespace(
            payment_notice=None,
            bank_name="بانک ملت",
            owner_name="",
            owner_family=None,
            card_number="6104338812345678",
            account_number=None,
            shaba=None,
        )
        text = messages.account_details(account)
        self.assertIn("6104338812345678", text)
        self.assertNotIn("شماره حساب", text)
        self.assertNotIn("شماره شبا", text)
        self.assertNotIn("به نام", text)


if __name__ == "__main__":
    unittest.main()
