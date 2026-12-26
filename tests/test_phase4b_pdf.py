"""Phase 4B (T-12): a PDF receipt reaches the admin as a file with approve buttons."""

import contextlib
import unittest

from sqlalchemy.orm import sessionmaker

from src.commerce.models import PaymentAccount
from src.topup import admin as topup_admin, flow, service
from src.topup import messages as topup_messages
from src.topup.receipt import MAX_RECEIPT_BYTES
from src.users.models import User
from tests.admin_db import fixed_access
from tests.test_phase1_bot_conversation import BotCase
from tests.test_topup_handlers import FakeMessenger
from tests.topup_db import make_engine

PDF = b"%PDF-1.7\n%fake"
BIG = MAX_RECEIPT_BYTES + 1


class PdfReceiptTest(BotCase):
    def doc(self, mime="application/pdf", size=1000):
        self.send(
            document={
                "file_id": "d",
                "file_unique_id": "d",
                "mime_type": mime,
                "file_size": size,
            }
        )

    def setUp(self):
        super().setUp()
        self.start_step("UPLOAD_RECEIPT")

    def test_a_pdf_is_accepted_and_stored_like_an_image(self):
        self.bot.download_file.return_value = PDF
        self.doc()
        self.assertEqual(len(self.payments()), 1)
        self.assertEqual(self.payments()[0].receipt_file_id, "d")

    def test_a_declared_pdf_with_other_bytes_is_refused_and_the_step_stays(self):
        self.bot.download_file.return_value = b"<html>not a pdf</html>"
        self.doc()
        self.assertEqual(self.texts(), [topup_messages.BAD_RECEIPT])
        self.assertEqual(self.payments(), [])
        self.assertEqual(self.step(), "UPLOAD_RECEIPT")

    def test_a_declared_size_over_the_limit_is_refused_before_downloading(self):
        self.doc(size=BIG)
        self.assertEqual(self.texts(), [topup_messages.RECEIPT_TOO_LARGE])
        self.bot.get_file.assert_not_called()
        self.bot.download_file.assert_not_called()
        self.assertEqual(self.step(), "UPLOAD_RECEIPT")

    def test_the_real_length_is_checked_when_the_declared_size_is_missing(self):
        self.bot.download_file.return_value = PDF + b"0" * BIG
        self.doc(size=None)
        self.assertEqual(self.texts(), [topup_messages.RECEIPT_TOO_LARGE])
        self.assertEqual(self.payments(), [])

    def test_the_limit_itself_is_accepted(self):
        self.bot.download_file.return_value = PDF + b"0" * (
            MAX_RECEIPT_BYTES - len(PDF)
        )
        self.doc(size=MAX_RECEIPT_BYTES)
        self.assertEqual(len(self.payments()), 1)

    def test_image_documents_and_photos_keep_working(self):
        self.doc(mime="image/png")
        self.assertEqual(len(self.payments()), 1)
        self.assertEqual(self.step(), None)

    def test_a_photo_works_as_before(self):
        self.send_photo()
        self.assertEqual(len(self.payments()), 1)

    def test_other_document_types_get_the_updated_prompt(self):
        self.doc(mime="application/zip")
        self.assertEqual(self.texts(), [topup_messages.BAD_RECEIPT])
        self.assertIn("PDF", topup_messages.BAD_RECEIPT)
        self.assertIn("PDF", topup_messages.AMOUNT_ACCEPTED)
        self.assertEqual(self.payments(), [])


class AdminCardTest(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=111, username="user_one", balance=0))
        self.db.add(PaymentAccount(id=5, bonus_threshold=500_000, bonus_percent=15))
        self.db.commit()
        self.customer, self.admin_msg = FakeMessenger(), FakeMessenger()
        self.admin = topup_admin.TopupAdmin(
            lambda: contextlib.nullcontext(self.db),
            fixed_access([999]),
            self.customer,
            self.admin_msg,
        )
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

    def test_pdf_bytes_are_sent_as_a_named_file_then_the_card_with_buttons(self):
        self.customer.download_receipt = lambda ref: PDF
        self.admin.post_card(self.payment.id)
        self.assertEqual(self.admin_msg.photos, [])
        ((chat_id, data, name, caption),) = self.admin_msg.documents
        self.assertEqual((chat_id, data), (999, PDF))
        self.assertEqual(name, f"receipt-{self.payment.id}.pdf")
        self.assertIn(f"#{self.payment.id}", caption)
        self.assertIsNotNone(self.admin_msg.sent[0][2])  # the approve buttons

    def test_the_choice_follows_the_bytes_not_the_declared_type(self):
        self.customer.download_receipt = lambda ref: b"\x89PNG\r\n"
        self.admin.post_card(self.payment.id)
        self.assertEqual(len(self.admin_msg.photos), 1)
        self.assertEqual(self.admin_msg.documents, [])

    def test_the_card_is_sent_even_when_the_file_upload_fails(self):
        self.customer.download_receipt = lambda ref: PDF

        def boom(*args):
            raise RuntimeError("telegram down")

        self.admin_msg.send_document = boom
        self.admin.post_card(self.payment.id)
        self.assertEqual(len(self.admin_msg.sent), 1)


class TelebotMessengerTest(unittest.TestCase):
    def test_the_bytes_are_uploaded_with_the_file_name(self):
        from unittest.mock import MagicMock

        from src.telegram.topup.messenger import TelebotMessenger

        bot = MagicMock()
        TelebotMessenger(bot).send_document(999, PDF, "receipt-7.pdf", "cap")
        args, kwargs = bot.send_document.call_args
        self.assertEqual(args, (999, PDF))
        self.assertEqual(kwargs["visible_file_name"], "receipt-7.pdf")
        self.assertEqual(kwargs["caption"], "cap")


if __name__ == "__main__":
    unittest.main()
