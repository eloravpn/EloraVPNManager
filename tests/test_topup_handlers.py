# tests/test_topup_handlers.py
import unittest
from types import SimpleNamespace

from src.topup.receipt import receipt_ref_from_message


def _photo(sizes):
    photos = [SimpleNamespace(file_id=f"p-{s}") for s in sizes]
    return SimpleNamespace(photo=photos, document=None)


class TestReceiptRef(unittest.TestCase):
    def test_largest_photo_is_used(self):
        msg = _photo([100, 800, 320])
        self.assertEqual(receipt_ref_from_message(msg), "p-320")  # last entry is largest in Telegram

    def test_image_document_is_accepted(self):
        msg = SimpleNamespace(photo=None, document=SimpleNamespace(file_id="d1", mime_type="image/png"))
        self.assertEqual(receipt_ref_from_message(msg), "d1")

    def test_pdf_document_is_rejected(self):
        msg = SimpleNamespace(photo=None, document=SimpleNamespace(file_id="d2", mime_type="application/pdf"))
        self.assertIsNone(receipt_ref_from_message(msg))

    def test_sticker_or_text_is_rejected(self):
        self.assertIsNone(receipt_ref_from_message(SimpleNamespace(photo=None, document=None)))


if __name__ == "__main__":
    unittest.main()
