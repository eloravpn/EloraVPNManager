# tests/test_topup_handlers.py
import contextlib
import unittest
from types import SimpleNamespace

from sqlalchemy.orm import sessionmaker

from src.commerce.models import PaymentAccount
from src.topup import admin as topup_admin, flow, service
from src.topup.receipt import receipt_ref_from_message
from src.users.models import User
from tests.admin_db import fixed_access
from tests.topup_db import make_engine


def _photo(sizes):
    photos = [SimpleNamespace(file_id=f"p-{s}") for s in sizes]
    return SimpleNamespace(photo=photos, document=None)


class TestReceiptRef(unittest.TestCase):
    def test_largest_photo_is_used(self):
        msg = _photo([100, 800, 320])
        self.assertEqual(
            receipt_ref_from_message(msg), "p-320"
        )  # last entry is largest in Telegram

    def test_image_document_is_accepted(self):
        msg = SimpleNamespace(
            photo=None, document=SimpleNamespace(file_id="d1", mime_type="image/png")
        )
        self.assertEqual(receipt_ref_from_message(msg), "d1")

    def test_pdf_document_is_accepted(self):
        msg = SimpleNamespace(
            photo=None,
            document=SimpleNamespace(file_id="d2", mime_type="application/pdf"),
        )
        self.assertEqual(receipt_ref_from_message(msg), "d2")

    def test_other_documents_are_rejected(self):
        for mime in ("application/zip", "text/plain", "application/pdfx-not", None):
            msg = SimpleNamespace(
                photo=None, document=SimpleNamespace(file_id="d3", mime_type=mime)
            )
            self.assertIsNone(receipt_ref_from_message(msg), mime)

    def test_sticker_or_text_is_rejected(self):
        self.assertIsNone(
            receipt_ref_from_message(SimpleNamespace(photo=None, document=None))
        )


class FakeMessenger:
    def __init__(self):
        self.sent = []
        self.photos = []
        self.documents = []
        self.downloaded = []

    def send_text(self, chat_id, text, buttons=None):
        self.sent.append((chat_id, text, buttons))

    def send_photo(self, chat_id, photo_ref, caption, buttons=None):
        self.photos.append((chat_id, photo_ref, caption))

    def send_document(self, chat_id, data, filename, caption, buttons=None):
        self.documents.append((chat_id, data, filename, caption))

    def download_receipt(self, photo_ref):
        self.downloaded.append(photo_ref)
        return b"receipt-bytes"


class TestAdminFlow(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=111, username="user_one", balance=0))
        self.db.add(PaymentAccount(id=5, bonus_threshold=500_000, bonus_percent=15))
        self.db.commit()
        self.customer = FakeMessenger()
        self.admin_msg = FakeMessenger()
        self.admin = topup_admin.TopupAdmin(
            lambda: contextlib.nullcontext(self.db),
            fixed_access([999]),
            self.customer,
            self.admin_msg,
        )
        self.payment = self._submit(600_000, "h1")

    def _submit(self, amount, fingerprint):
        flow.set_step(
            self.db,
            111,
            "customer",
            "UPLOAD_RECEIPT",
            {"account_id": 5, "amount": amount},
        )
        return service.submit_topup(
            self.db,
            chat_id=111,
            user_id=1,
            account_id=5,
            submitted_amount=amount,
            receipt_file_id="f",
            receipt_fingerprint=fingerprint,
        )

    def test_non_admin_callback_is_refused_and_nothing_is_approved(self):
        result = self.admin.handle_callback(
            user_id=777, chat_id=777, data=f"tu:a:{self.payment.id}"
        )
        self.assertEqual(result, topup_admin.messages.NOT_ADMIN)
        self.assertEqual(self.db.get(User, 1).balance, 0)
        self.assertEqual(self.customer.sent, [])

    def test_approve_credits_and_notifies_customer(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:a:{self.payment.id}"
        )
        self.assertEqual(self.db.get(User, 1).balance, 690_000)
        chat_id, text, _ = self.customer.sent[-1]
        self.assertEqual(chat_id, 111)
        self.assertIn("690,000", text)

    def test_double_approve_reports_already_processed_without_raising(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:a:{self.payment.id}"
        )
        result = self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:a:{self.payment.id}"
        )
        self.assertIn("تأیید شده", result)
        self.assertEqual(self.db.get(User, 1).balance, 690_000)
        self.assertEqual(len(self.customer.sent), 1)

    def test_adjust_flow_credits_final_amount_and_tells_customer(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:adj:{self.payment.id}"
        )
        self.admin.handle_adjust_input(999, "520000")
        self.assertIn("78,000", self.admin_msg.sent[-1][1])
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:ok:{self.payment.id}"
        )
        self.assertEqual(self.db.get(User, 1).balance, 598_000)
        self.assertIn("598,000", self.customer.sent[-1][1])

    def test_confirm_with_wrong_payment_id_is_refused(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:adj:{self.payment.id}"
        )
        self.admin.handle_adjust_input(999, "520000")
        result = self.admin.handle_callback(user_id=999, chat_id=999, data="tu:ok:9999")
        self.assertEqual(result, topup_admin.messages.EXPIRED)
        self.assertEqual(self.db.get(User, 1).balance, 0)

    def test_reject_notifies_customer_with_reason(self):
        self.admin.reject(999, self.payment.id, reason="blurry")
        chat_id, text, _ = self.customer.sent[-1]
        self.assertEqual(chat_id, 111)
        self.assertIn("blurry", text)
        self.assertIn("تأیید نشد", text)
        self.assertEqual(
            self.admin.approve(999, self.payment.id),
            topup_admin.messages.ALREADY_PROCESSED.format(status="رد شده"),
        )

    def test_card_goes_to_each_admin_with_three_buttons(self):
        self.admin.post_card(self.payment.id)
        chat_id, text, buttons = self.admin_msg.sent[0]
        self.assertEqual(chat_id, 999)
        self.assertEqual(len(buttons[0]), 3)
        self.assertNotIn("رسید تکراری", text)

    def test_card_includes_receipt_reuploaded_from_customer_bot(self):
        # Telegram file_ids are per-bot: the admin bot must get the bytes, not the customer bot's file_id.
        self.admin.post_card(self.payment.id)
        self.assertEqual(self.customer.downloaded, ["f"])
        self.assertEqual(len(self.admin_msg.photos), 1)
        chat_id, photo_ref, caption = self.admin_msg.photos[0]
        self.assertEqual(chat_id, 999)
        self.assertEqual(photo_ref, b"receipt-bytes")
        self.assertIn(f"#{self.payment.id}", caption)

    def test_card_is_still_sent_when_receipt_download_fails(self):
        def boom(_ref):
            raise RuntimeError("telegram down")

        self.customer.download_receipt = boom
        self.admin.post_card(self.payment.id)
        self.assertEqual(self.admin_msg.photos, [])
        self.assertEqual(len(self.admin_msg.sent), 1)

    def test_duplicate_receipt_is_flagged_on_card(self):
        self.admin.reject(999, self.payment.id)
        second = self._submit(600_000, "h1")
        self.admin.post_card(second.id)
        self.assertIn(f"#{self.payment.id}", self.admin_msg.sent[-1][1])


class TestPendingList(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(User(id=1, telegram_chat_id=111, username="user_one", balance=0))
        self.db.add(PaymentAccount(id=5, bonus_threshold=500_000, bonus_percent=15))
        self.db.commit()
        self.customer = FakeMessenger()
        self.admin_msg = FakeMessenger()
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

    def test_pending_list_shows_open_requests_with_card_buttons(self):
        self.admin.list_pending(999, 999)
        chat_id, text, buttons = self.admin_msg.sent[-1]
        self.assertEqual(chat_id, 999)
        self.assertEqual(buttons[0][0].token, f"tu:card:{self.payment.id}")
        self.assertIn(f"#{self.payment.id}", buttons[0][0].label)

    def test_pending_list_is_empty_after_a_decision(self):
        self.admin.approve(999, self.payment.id)
        self.admin.list_pending(999, 999)
        self.assertEqual(self.admin_msg.sent[-1][1], topup_admin.messages.NO_PENDING)

    def test_pending_list_refuses_non_admin(self):
        self.admin.list_pending(777, 777)
        self.assertEqual(self.admin_msg.sent[-1][1], topup_admin.messages.NOT_ADMIN)

    def test_card_button_reopens_the_card(self):
        self.admin.handle_callback(
            user_id=999, chat_id=999, data=f"tu:card:{self.payment.id}"
        )
        chat_id, text, buttons = self.admin_msg.sent[-1]
        self.assertIn(f"#{self.payment.id}", text)
        self.assertEqual(len(buttons[0]), 3)


if __name__ == "__main__":
    unittest.main()
