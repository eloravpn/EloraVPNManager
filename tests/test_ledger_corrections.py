"""Cancel, reverse and adjust replace Delete: after every action the balance is
the sum of the customer's transactions, and the customer hears about it once."""

import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

import src.accounts.service as account_service
import src.commerce.router as commerce_router
import src.commerce.service as commerce
import src.users.service as user_service
from src.accounts.models import Account
from src.commerce.exc import (
    DuplicateRequestError,
    HasHistoryError,
    InvalidDiscountError,
    OrderInDeliveryError,
    OrderNeedsServiceError,
    OrderStatusConflictError,
    PaymentNotReversibleError,
    PaymentPaidStatusError,
)
from src.commerce.models import Order, Payment, PaymentAccount, Service, Transaction
from src.commerce.schemas import (
    ManualTransactionCreate,
    OrderCreate,
    OrderModify,
    OrderStatus,
    PaymentCreate,
    PaymentMethod,
    PaymentModify,
    PaymentStatus,
    PaymentWithOrderCreate,
    ReasonRequest,
    TransactionType,
)
from src import messages
from src.jobs import ledger_jobs
from src.users.models import User
from tests.referral_db import make_engine

BOSS = SimpleNamespace(username="boss")


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(
            extra_tables=[Payment.__table__, PaymentAccount.__table__]
        )
        self.addCleanup(self.engine.dispose)
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()
        self.addCleanup(self.db.close)
        self.db.add(User(id=1, username="buyer", first_name="Ali", balance=0))
        self.db.add(Service(id=1, name="<Gold>", duration=30, price=100000, discount=0))
        self.db.add(PaymentAccount(id=5, user_id=1, card_number="1"))
        self.db.commit()
        self.user = self.db.get(User, 1)
        patcher = patch.object(commerce, "_send_notification")
        self.notice = patcher.start()
        self.addCleanup(patcher.stop)

    def balance(self):
        with self.Session() as db:
            return db.get(User, 1).balance

    def assertBalance(self, expected):
        self.assertEqual(self.balance(), expected)
        with self.Session() as db:
            self.assertEqual(commerce.get_balance_differences(db), [])

    def credit(self, amount, request_id="request-0", **fields):
        return commerce.add_manual_transaction(
            self.db,
            self.user,
            ManualTransactionCreate(
                user_id=1,
                amount=amount,
                reason="a <b>",
                request_id=request_id,
                **fields,
            ),
            admin="boss",
        )

    def pay(self, total=200000, bonus=0):
        """A paid payment, with its bonus the way a bot top-up books it."""
        payment = commerce.create_payment(
            self.db,
            db_user=self.user,
            payment=PaymentCreate(
                user_id=1,
                total=total,
                method=PaymentMethod.money_order,
                status=PaymentStatus.paid,
            ),
            db_payment_account=self.db.get(PaymentAccount, 5),
        )
        if bonus:
            self.db.add(
                Transaction(
                    user_id=1,
                    payment_id=payment.id,
                    amount=bonus,
                    type=TransactionType.bonus,
                )
            )
            commerce._change_balance(self.db, 1, bonus)
            self.db.commit()
        self.notice.reset_mock()
        return payment

    def order(self, status=OrderStatus.paid, **fields):
        order = commerce.create_order(
            db=self.db,
            db_user=self.user,
            db_service=self.db.get(Service, 1),
            order=OrderCreate(user_id=1, status=status, **fields),
        )
        self.notice.reset_mock()
        return order

    def text(self):
        self.assertEqual(self.notice.call_count, 1)
        return self.notice.call_args.kwargs["message"]


class ManualTransactionTest(LedgerCase):
    def test_an_adjustment_stores_who_and_why_and_escapes_the_reason(self):
        row = self.credit(5000)
        self.assertEqual(row.type, TransactionType.adjustment)
        self.assertEqual((row.created_by, row.reason), ("boss", "a <b>"))
        self.assertBalance(5000)
        self.assertIn("a &lt;b&gt;", self.text())

    def test_it_may_leave_a_debt(self):
        self.credit(-5000)
        self.assertBalance(-5000)

    def test_the_same_form_twice_is_booked_once(self):
        self.credit(5000)
        with self.assertRaises(DuplicateRequestError):
            self.credit(5000)
        self.assertBalance(5000)
        self.assertEqual(self.notice.call_count, 1)

    def test_bad_input_is_refused(self):
        good = dict(user_id=1, amount=10, reason="because", request_id="12345678")
        ManualTransactionCreate(**good)
        for bad in (
            {"amount": 0},
            {"amount": 10**13},
            {"reason": "  "},
            {"type": "ORDER"},
            {"type": "PAYMENT"},
            {"type": "BONUS", "amount": -10},
            {"request_id": ""},
        ):
            with self.subTest(bad), self.assertRaises(ValidationError):
                ManualTransactionCreate(**{**good, **bad})


class ReversePaymentTest(LedgerCase):
    def reverse(self, payment, db=None):
        return commerce.reverse_payment(
            db or self.db, payment, admin="boss", reason="fake <receipt>"
        )

    def test_the_amount_and_the_bonus_come_back_once_with_one_message(self):
        payment = self.pay(200000, bonus=20000)
        with self.Session() as other:
            stale = other.get(Payment, payment.id)
            self.reverse(payment)
            with self.assertRaises(PaymentNotReversibleError):
                self.reverse(stale, db=other)
        self.assertEqual(payment.status, PaymentStatus.canceled)
        self.assertBalance(0)
        text = self.text()
        self.assertIn("220,000", text)
        self.assertIn("fake &lt;receipt&gt;", text)
        rows = self.db.query(Transaction).filter_by(type=TransactionType.adjustment)
        self.assertEqual(sorted(r.amount for r in rows), [-200000, -20000])
        self.assertTrue(all(r.reverses_transaction_id for r in rows))
        self.assertEqual({r.payment_account_id for r in rows}, {5})

    def test_spent_money_becomes_a_debt_and_the_order_stays(self):
        payment = self.pay(100000)
        order = self.order()
        self.reverse(payment)
        self.assertBalance(-100000)
        self.assertEqual(order.status, OrderStatus.paid)

    def test_a_payment_without_transactions_only_changes_status(self):
        self.db.add(Payment(id=9, user_id=1, total=5, status=PaymentStatus.paid))
        self.db.commit()
        payment = self.db.get(Payment, 9)
        self.reverse(payment)
        self.assertEqual(payment.status, PaymentStatus.canceled)
        self.assertBalance(0)
        self.assertNotIn("➖", self.text())

    def test_a_canceled_payment_is_final(self):
        payment = self.pay()
        self.reverse(payment)
        with self.assertRaises(PaymentPaidStatusError):
            commerce.update_payment(
                self.db,
                payment,
                PaymentModify(
                    total=200000,
                    status=PaymentStatus.paid,
                    method=PaymentMethod.money_order,
                ),
            )
        self.assertBalance(0)


class CancelOrderTest(LedgerCase):
    def cancel(self, order):
        return commerce.cancel_order(self.db, order, admin="boss", reason="no <stock>")

    def test_each_state_sends_one_message(self):
        self.pay(100000)
        for status in (OrderStatus.open, OrderStatus.pending, OrderStatus.paid):
            with self.subTest(status):
                order = self.order(status)
                self.cancel(order)
                self.assertEqual(order.status, OrderStatus.canceled)
                self.assertEqual(
                    (order.canceled_by, order.cancel_reason), ("boss", "no <stock>")
                )
                self.assertBalance(100000)
                text = self.text()
                self.assertIn("no &lt;stock&gt;", text)
                self.assertIn("&lt;Gold&gt;", text)
                self.assertEqual("➕" in text, status == OrderStatus.paid)

    def test_money_already_returned_is_not_returned_again(self):
        self.pay(100000)
        order = self.order()
        self.db.add(
            Transaction(
                user_id=1, order_id=order.id, amount=30000, type=TransactionType.bonus
            )
        )
        commerce._change_balance(self.db, 1, 30000)
        self.db.commit()
        self.cancel(order)
        self.assertBalance(100000)

    def test_an_order_in_delivery_is_not_refunded(self):
        self.pay(100000)
        order = self.order()
        self.assertTrue(commerce.start_delivery(self.db, order))
        with self.assertRaises(OrderInDeliveryError):
            self.cancel(order)
        self.assertBalance(0)
        commerce.stop_delivery(self.db, order.id)
        self.cancel(order)
        self.assertBalance(100000)
        # and the job does not deliver what was canceled
        self.assertFalse(commerce.start_delivery(self.db, order))

    def test_a_mark_left_by_a_crash_expires(self):
        self.pay(100000)
        order = self.order()
        commerce.start_delivery(self.db, order)
        with patch.object(commerce, "DELIVERY_LIMIT", timedelta(seconds=-5)):
            self.cancel(order)
        self.assertBalance(100000)

    def test_completing_a_paid_order_keeps_its_price(self):
        self.pay(100000)
        order = self.order()
        commerce.update_order(
            self.db,
            order,
            OrderModify(
                duration=30,
                total=10000000,
                total_discount_amount=0,
                status=OrderStatus.completed,
            ),
        )
        self.assertEqual(order.total, 100000)

    def test_editing_cannot_cancel_without_the_refund(self):
        order = self.order(OrderStatus.open)
        with self.assertRaises(OrderStatusConflictError):
            commerce.update_order(
                self.db,
                order,
                OrderModify(
                    duration=30,
                    total=100000,
                    total_discount_amount=0,
                    status=OrderStatus.canceled,
                ),
            )


class RefusalTest(LedgerCase):
    def custom(self, status):
        return commerce.create_order(
            db=self.db,
            db_user=self.user,
            order=OrderCreate(
                user_id=1,
                duration=30,
                total=1000,
                total_discount_amount=0,
                status=status,
            ),
        )

    def test_an_order_without_a_service_cannot_be_paid(self):
        self.pay()
        with self.assertRaises(OrderNeedsServiceError):
            self.custom(OrderStatus.paid)
        with self.assertRaises(OrderNeedsServiceError):
            commerce.create_payment_with_order(
                self.db,
                self.user,
                PaymentWithOrderCreate(
                    user_id=1,
                    total=1000,
                    status=PaymentStatus.paid,
                    order_status=OrderStatus.paid,
                ),
            )
        order = self.custom(OrderStatus.open)
        with self.assertRaises(OrderNeedsServiceError):
            commerce.update_order_status(self.db, order, OrderStatus.paid)
        self.assertBalance(200000)

    def test_an_old_paid_order_without_a_service_can_be_completed(self):
        self.db.add(Order(id=9, user_id=1, total=0, status=OrderStatus.paid))
        self.db.commit()
        self.assertIn("9", ledger_jobs.ledger_report(self.db))
        order = commerce.update_order_status(
            self.db, self.db.get(Order, 9), OrderStatus.completed
        )
        self.assertEqual(order.status, OrderStatus.completed)
        self.assertEqual(ledger_jobs.ledger_report(self.db), "")

    def test_the_discount_stays_between_zero_and_the_price(self):
        with self.assertRaises(ValidationError):
            OrderCreate(user_id=1, status=OrderStatus.open, extra_discount=-1)
        with self.assertRaises(InvalidDiscountError):
            self.order(OrderStatus.open, extra_discount=100001)
        order = self.order(OrderStatus.open, extra_discount=100000)
        for discount in (-1, 100001):
            with self.subTest(discount), self.assertRaises(InvalidDiscountError):
                commerce.update_order(
                    self.db,
                    order,
                    OrderModify(
                        duration=30,
                        total=100000,
                        total_discount_amount=discount,
                        status=OrderStatus.open,
                    ),
                )

    def test_rows_with_history_are_not_deleted(self):
        self.pay()
        self.db.add(
            Account(
                id=10,
                user_id=1,
                host_zone_id=1,
                uuid="00000000-0000-4000-8000-000000000010",
                email="a@x",
            )
        )
        self.db.commit()
        order = commerce.create_order(
            db=self.db,
            db_user=self.user,
            db_account=self.db.get(Account, 10),
            db_service=self.db.get(Service, 1),
            order=OrderCreate(user_id=1, status=OrderStatus.paid),
        )
        for remove, row in (
            (user_service.remove_user, self.user),
            (commerce.remove_service, self.db.get(Service, 1)),
            (commerce.remove_payment_account, self.db.get(PaymentAccount, 5)),
            (account_service.remove_account, self.db.get(Account, 10)),
        ):
            with self.subTest(remove.__name__), self.assertRaises(HasHistoryError):
                remove(self.db, row)
        commerce.cancel_order(self.db, order)
        with patch.object(self.db, "delete") as delete:
            account_service.remove_account(self.db, self.db.get(Account, 10))
        delete.assert_called_once()

    def test_a_service_without_orders_is_still_deleted(self):
        with patch.object(self.db, "delete") as delete:
            commerce.remove_service(self.db, self.db.get(Service, 1))
        delete.assert_called_once()


class RoutesTest(LedgerCase):
    def test_nothing_deletes_an_order_a_payment_or_a_transaction(self):
        for router in (
            commerce_router.order_router,
            commerce_router.payment_router,
            commerce_router.transaction_router,
        ):
            for route in router.routes:
                self.assertNotIn("DELETE", route.methods, route.path)

    def test_the_previews_match_what_happens(self):
        payment = self.pay(200000, bonus=20000)
        order = self.order()
        self.credit(7000)
        preview = commerce_router.preview_cancel_order(order.id, self.db, BOSS)
        self.assertEqual((preview["change"], preview["balance"]), (100000, 127000))
        self.assertEqual([r["amount"] for r in preview["recent_adjustments"]], [7000])
        reason = ReasonRequest(reason="because")
        commerce_router.cancel_order(order.id, reason, self.db, BOSS)
        self.assertBalance(227000)

        preview = commerce_router.preview_reverse_payment(payment.id, self.db, BOSS)
        self.assertEqual((preview["change"], preview["balance"]), (-220000, 227000))
        commerce_router.reverse_payment(payment.id, reason, self.db, BOSS)
        self.assertBalance(7000)
        with self.assertRaises(HTTPException) as ctx:
            commerce_router.reverse_payment(payment.id, reason, self.db, BOSS)
        self.assertEqual(ctx.exception.status_code, 409)

    def test_the_warning_lists_old_manual_credits_only(self):
        self.pay(200000, bonus=20000)
        order = self.order()
        referral = messages.REFERRAL_BONUS_DESCRIPTION.format(full_name="Sara")
        for amount, description in ((4000, "<b>refund</b> &amp; sorry"), (9, referral)):
            self.db.add(
                Transaction(
                    user_id=1,
                    amount=amount,
                    description=description,
                    type=TransactionType.bonus,
                )
            )
        self.db.commit()
        preview = commerce_router.preview_cancel_order(order.id, self.db, BOSS)
        self.assertEqual(
            [(r["amount"], r["reason"]) for r in preview["recent_adjustments"]],
            [(4000, "refund & sorry")],
        )


class DailyCheckTest(LedgerCase):
    def test_it_reports_a_difference_and_changes_nothing(self):
        self.credit(5000)
        self.db.query(User).update({"balance": 9000})
        self.db.commit()
        report = ledger_jobs.ledger_report(self.db)
        self.assertIn("9,000", report)
        self.assertIn("5,000", report)
        self.assertEqual(self.balance(), 9000)


if __name__ == "__main__":
    unittest.main()
