import unittest
from unittest import mock

from pydantic import ValidationError

from src.commerce.exc import NoEnoughBalanceError
from src.commerce.schemas import PaymentCreate, PaymentModify
from src.telegram import utils


class TestPurchaseButton(unittest.TestCase):
    def _tap(self, message_id):
        return utils.place_paid_order_once(
            chat_id=111, message_id=message_id, account_id=0, service_id=1
        )

    def test_one_confirmation_message_buys_once(self):
        with mock.patch.object(utils, "place_paid_order") as place:
            self.assertIsNotNone(self._tap(1))
            self.assertIsNone(self._tap(1))
            self.assertIsNotNone(self._tap(2))  # a new confirmation still buys

        self.assertEqual(place.call_count, 2)

    def test_a_purchase_that_failed_can_be_retried(self):
        with mock.patch.object(
            utils, "place_paid_order", side_effect=NoEnoughBalanceError(1)
        ):
            with self.assertRaises(NoEnoughBalanceError):
                self._tap(3)

        with mock.patch.object(utils, "place_paid_order") as place:
            self.assertIsNotNone(self._tap(3))
        place.assert_called_once()

    def test_an_unclear_failure_keeps_the_button_used(self):
        # it may have been charged already: a second tap must not charge again
        with mock.patch.object(utils, "place_paid_order", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self._tap(4)

        with mock.patch.object(utils, "place_paid_order") as place:
            self.assertIsNone(self._tap(4))
        place.assert_not_called()


class TestPaymentTotal(unittest.TestCase):
    def test_negative_total_is_rejected(self):
        for schema in (PaymentCreate, PaymentModify):
            with self.assertRaises(ValidationError):
                schema(total=-1)
            self.assertEqual(schema(total=0).total, 0)


if __name__ == "__main__":
    unittest.main()
