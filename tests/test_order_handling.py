"""Phase 2: edit, pay, complete and refund are separate actions, each happens
once, and the balance stays the sum of the customer's transactions."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi import HTTPException

import src.commerce.router as commerce_router
import src.commerce.service as commerce
from src.accounts.models import Account
from src.commerce.exc import (
    AccountOwnershipError,
    DuplicateRequestError,
    InvalidDiscountError,
    MaxOpenOrderError,
    MaxPendingOrderError,
    NoEnoughBalanceError,
    OrderInDeliveryError,
    OrderNeedsAccountError,
    OrderNeedsServiceError,
    OrderNotEditableError,
    OrderStatusConflictError,
    PriceChangedError,
    RefundTooHighError,
    ReserveAlreadyExistsError,
    UserBannedError,
)
from src.commerce.models import Order, Payment, PaymentAccount, Service, Transaction
from src.commerce.schemas import (
    OrderComplete,
    OrderCreate,
    OrderModify,
    OrderPay,
    OrderRefund,
    OrderStatus,
    TransactionType,
)
from src.discount import service as discount_service
from src.discount.models import DiscountCode, DiscountOffer, DiscountUse
from src.discount.rules import check_customer, purchase_stats
from src.discount.exc import DiscountRefused
from src.discount.schemas import DiscountType, OfferKind
from src.jobs import account_jobs
from src.referral.service import _has_qualifying_order
from src.users.models import User
from tests.test_ledger_corrections import BOSS, LedgerCase

OPEN, PENDING, PAID, COMPLETED = (
    OrderStatus.open,
    OrderStatus.pending,
    OrderStatus.paid,
    OrderStatus.completed,
)


class OrderCase(LedgerCase):
    def setUp(self):
        super().setUp()
        self.db.add(
            Service(id=2, name="Silver", duration=60, data_limit=5, price=150000)
        )
        self.db.commit()

    def account(self, id_=10, user_id=1, **fields):
        fields.setdefault("enable", True)
        account = Account(
            id=id_,
            user_id=user_id,
            host_zone_id=1,
            uuid=f"00000000-0000-4000-8000-{id_:012d}",
            email=f"acc{id_}",
            modified_at=datetime(2026, 1, 1),
            **fields,
        )
        self.db.add(account)
        self.db.commit()
        return account

    def service(self, id_=1):
        return self.db.get(Service, id_)

    def modify(self, order, service=None, status=OPEN, **fields):
        fields.setdefault("total_discount_amount", 0)
        return commerce.update_order(
            self.db, order, OrderModify(status=status, **fields), service
        )

    def take(self, order, price=100000, **fields):
        return commerce.pay_order(
            self.db,
            order,
            OrderPay(price=price, **fields),
            db_payment_account=self.db.get(PaymentAccount, 5),
            admin="boss",
        )

    def rows(self, model):
        with self.Session() as db:
            return db.query(model).order_by(model.id).all()


class EditTest(OrderCase):
    def test_an_open_order_stays_open_and_a_new_plan_sets_everything(self):
        order = self.order(OPEN)
        # what the client says about a plan's price and size is ignored
        self.modify(
            order,
            self.service(2),
            total=1,
            data_limit=9,
            duration=9,
            total_discount_amount=20000,
        )
        self.assertEqual(
            (order.status, order.service_id, order.total, order.duration),
            (OPEN, 2, 150000, 60),
        )
        self.assertEqual((order.data_limit, order.total_discount_amount), (5, 20000))

    def test_saving_twice_changes_nothing_and_keeps_the_old_price(self):
        order = self.order(OPEN)
        self.service().price = 900000
        self.db.commit()
        for _ in range(2):
            self.modify(order, self.service(), total_discount_amount=5000)
        self.assertEqual((order.total, order.total_discount_amount), (100000, 5000))

    def test_another_open_or_pending_order_still_blocks(self):
        order = self.order(OPEN)
        for status, error in (
            (OPEN, MaxOpenOrderError),
            (PENDING, MaxPendingOrderError),
        ):
            other = Order(user_id=1, service_id=1, status=status, total=1)
            self.db.add(other)
            self.db.commit()
            with self.subTest(status), self.assertRaises(error):
                self.modify(order, self.service(), status=status)
            self.db.delete(other)
            self.db.commit()
        self.modify(order, self.service(), status=PENDING)
        self.assertEqual(order.status, PENDING)

    def test_refusals(self):
        order = self.order(OPEN)
        self.account(20, user_id=2)
        for status in (PAID, COMPLETED, OrderStatus.canceled):
            with self.subTest(status), self.assertRaises(OrderStatusConflictError):
                self.modify(order, self.service(), status=status)
        for discount in (-1, 100001):
            with self.subTest(discount), self.assertRaises(InvalidDiscountError):
                self.modify(order, self.service(), total_discount_amount=discount)
        with self.assertRaises(AccountOwnershipError):
            self.modify(order, self.service(), account_id=20)
        self.take(order, amount=100000)
        with self.assertRaises(OrderNotEditableError):
            self.modify(order, self.service())
        self.assertBalance(0)

    def test_a_stale_edit_does_not_reopen_a_paid_order(self):
        order = self.order(OPEN)
        with self.Session() as stale:
            old = stale.get(Order, order.id)
            self.take(order, amount=100000)
            with self.assertRaises(OrderStatusConflictError):
                commerce.update_order(
                    stale, old, OrderModify(status=OPEN), stale.get(Service, 1)
                )
        self.assertEqual(self.rows(Order)[0].status, PAID)


class PayTest(OrderCase):
    def test_the_missing_amount_is_paid_and_the_balance_ends_at_zero(self):
        self.credit(40000)
        order = self.order(OPEN)
        self.notice.reset_mock()
        preview = commerce_router.preview_pay_order(order.id, self.db, BOSS)
        self.assertEqual(preview, {"price": 100000, "balance": 40000, "missing": 60000})
        self.take(order, amount=60000)
        self.assertEqual(order.status, PAID)
        self.assertBalance(0)
        (payment,) = self.rows(Payment)
        self.assertEqual((payment.order_id, payment.total), (order.id, 60000))
        rows = self.rows(Transaction)[1:]
        self.assertEqual([r.amount for r in rows], [60000, -100000])
        self.assertEqual(rows[0].payment_account_id, 5)
        self.assertEqual({r.created_by for r in rows}, {"boss"})
        self.assertEqual(self.notice.call_count, 2)  # the deposit and the paid order

    def test_from_the_balance_no_payment_is_recorded(self):
        self.credit(100000)
        order = self.order(PENDING)
        self.notice.reset_mock()
        self.take(order)
        self.assertBalance(0)
        self.assertEqual(self.rows(Payment), [])
        self.assertIn("&lt;Gold&gt;", self.text())

    def test_a_debt_is_part_of_what_is_missing(self):
        self.user.balance = -500
        self.db.commit()
        free = self.order(OPEN, extra_discount=100000)
        preview = commerce_router.preview_pay_order(free.id, self.db, BOSS)
        self.assertEqual(preview["missing"], 0)
        self.take(free, price=0)
        order = self.order(OPEN)
        preview = commerce_router.preview_pay_order(order.id, self.db, BOSS)
        self.assertEqual(preview["missing"], 100500)
        with self.assertRaises(NoEnoughBalanceError):
            self.take(order, amount=100499)
        self.take(order, amount=preview["missing"])
        self.assertEqual((order.status, self.user.balance), (PAID, 0))

    def test_debt_is_allowed_only_when_asked(self):
        order = self.order(OPEN)
        with self.assertRaises(NoEnoughBalanceError):
            self.take(order, amount=30000)
        self.assertEqual(self.rows(Order)[0].status, OPEN)
        self.assertEqual(self.rows(Payment) + self.rows(Transaction), [])
        self.take(order, amount=30000, is_debt=True)
        self.assertBalance(-70000)

    def test_a_failure_after_the_payment_saves_nothing(self):
        order = self.order(OPEN)
        with patch.object(commerce, "_change_balance", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.take(order, amount=100000)
        self.assertEqual(self.rows(Order)[0].status, OPEN)
        self.assertEqual(self.rows(Payment) + self.rows(Transaction), [])
        self.notice.assert_not_called()

    def test_a_second_click_pays_once(self):
        order = self.order(OPEN)
        with self.Session() as stale:
            old = stale.get(Order, order.id)
            self.take(order, amount=100000)
            with self.assertRaises(OrderStatusConflictError):
                commerce.pay_order(stale, old, OrderPay(price=100000, amount=100000))
        self.assertBalance(0)
        self.assertEqual(len(self.rows(Payment)), 1)

    def test_refusals_leave_the_order_open(self):
        order = self.order(OPEN)
        with self.assertRaises(PriceChangedError):
            self.take(order, price=90000, amount=100000)
        account = self.account()
        reserve = Order(user_id=1, account_id=10, status=PAID)
        self.db.add(reserve)
        self.db.commit()
        self.modify(order, self.service(), account_id=10)
        with self.assertRaises(ReserveAlreadyExistsError):
            self.take(order, amount=100000)
        self.db.delete(reserve)
        account.user_id = 2
        self.db.commit()
        with self.assertRaises(AccountOwnershipError):
            self.take(order, amount=100000)
        self.user.banned = True
        self.db.commit()
        with self.assertRaises(UserBannedError):
            self.take(order, amount=100000)
        self.assertEqual(self.rows(Order)[0].status, OPEN)
        self.assertEqual(self.rows(Payment) + self.rows(Transaction), [])

    def test_a_free_order_moves_no_money(self):
        order = self.order(OPEN, extra_discount=100000)
        self.take(order, price=0)
        self.assertEqual(order.status, PAID)
        self.assertEqual(self.rows(Transaction), [])


class CompleteTest(OrderCase):
    def by_hand(self, order, account):
        return commerce.complete_order(self.db, order, account, by_hand=True)

    def test_by_hand_needs_an_account_of_the_customer(self):
        self.pay(100000)
        order = self.order()
        with self.assertRaises(OrderNeedsAccountError):
            self.by_hand(order, None)
        with self.assertRaises(AccountOwnershipError):
            self.by_hand(order, self.account(20, user_id=2))
        self.assertEqual(self.rows(Order)[0].status, PAID)
        self.account()
        done = commerce_router.complete_order(
            order.id, OrderComplete(account_id=10), self.db, BOSS
        )
        self.assertEqual((done.status, done.account_id), (COMPLETED, 10))
        self.assertEqual(self.notice.call_count, 1)
        with self.assertRaises(OrderStatusConflictError):
            self.by_hand(order, self.db.get(Account, 10))
        self.assertBalance(0)

    def test_the_job_and_an_admin_never_both_deliver(self):
        self.pay(100000)
        order, account = self.order(), self.account()
        self.assertTrue(commerce.start_delivery(self.db, order))
        with self.assertRaises(OrderInDeliveryError):
            self.by_hand(order, account)
        # the job itself is not stopped by its own mark
        commerce.complete_order(self.db, order, account)
        self.assertEqual(order.status, COMPLETED)

    def test_an_admin_first_stops_the_job(self):
        self.pay(100000)
        order = self.order()
        self.by_hand(order, self.account())
        self.assertFalse(commerce.start_delivery(self.db, order))

    def test_the_job_completes_an_order_whose_account_moved(self):
        account = self.account(user_id=2)
        self.db.add(Order(id=9, user_id=1, account_id=10, status=PAID, total=0))
        self.db.commit()
        commerce.complete_order(self.db, self.db.get(Order, 9), account)
        self.assertEqual(self.rows(Order)[0].status, COMPLETED)


class RefundTest(OrderCase):
    def delivered(self, account=None, at=None, **fields):
        self.pay(100000)
        order = commerce.create_order(
            db=self.db,
            db_user=self.user,
            db_service=self.service(),
            db_account=account,
            order=OrderCreate(user_id=1, status=PAID, **fields),
        )
        commerce.start_delivery(self.db, order)
        commerce.complete_order(self.db, order, account)
        if at:
            order.delivery_started_at = at
            self.db.commit()
        self.notice.reset_mock()
        return order

    def refund(self, order, amount=100000, request_id="refund-00"):
        return commerce.refund_order(
            self.db,
            order,
            OrderRefund(amount=amount, reason="slow <b>", request_id=request_id),
            admin="boss",
        )

    def test_a_full_refund_turns_the_service_off_with_one_message(self):
        account = self.account()
        order = self.delivered(account)
        preview = commerce_router.preview_refund_order(order.id, self.db, BOSS)
        self.assertEqual((preview["change"], preview["turns_off"]), (100000, True))
        self.refund(order)
        self.assertBalance(100000)
        self.assertEqual((order.status, order.refunded_amount), (COMPLETED, 100000))
        self.db.refresh(account)
        self.assertFalse(account.enable)
        # recent, or the sync job would not tell the servers
        self.assertGreater(
            account.modified_at, datetime.utcnow() - timedelta(minutes=1)
        )
        row = self.rows(Transaction)[-1]
        self.assertEqual(
            (row.order_id, row.created_by, row.reason, row.type),
            (order.id, "boss", "slow <b>", TransactionType.order),
        )
        text = self.text()
        self.assertIn("slow &lt;b&gt;", text)
        self.assertIn("acc10", text)
        with self.assertRaises(HTTPException):
            commerce_router.preview_refund_order(order.id, self.db, BOSS)

    def test_part_refunds_never_exceed_the_charge(self):
        order = self.delivered()
        self.refund(order, 30000, "refund-01")
        with self.assertRaises(RefundTooHighError) as caught:
            self.refund(order, 70001, "refund-02")
        self.assertEqual(caught.exception.limit, 70000)
        self.refund(order, 70000, "refund-03")
        self.assertBalance(100000)
        with self.assertRaises(RefundTooHighError):
            self.refund(order, 1, "refund-04")

    def test_the_same_form_twice_refunds_once(self):
        order = self.delivered()
        self.refund(order, 30000)
        with self.assertRaises(DuplicateRequestError):
            self.refund(order, 30000)
        # both passed the first look: the unique column decides
        with patch.object(commerce, "_has_rows", side_effect=[False, True]):
            with self.assertRaises(DuplicateRequestError):
                self.refund(order, 30000)
        self.assertBalance(30000)
        self.assertEqual(self.rows(Order)[0].refunded_amount, 30000)

    def test_two_admins_at_once_refund_once(self):
        order = self.delivered()
        with self.Session() as stale:
            old = stale.get(Order, order.id)
            self.refund(order, 60000, "refund-01")
            with patch.object(commerce, "get_order_refund", return_value=100000):
                with self.assertRaises(OrderStatusConflictError):
                    commerce.refund_order(
                        stale,
                        old,
                        OrderRefund(amount=60000, reason="two", request_id="refund-02"),
                        admin="boss",
                    )
        self.assertBalance(60000)

    def test_a_service_paid_by_a_later_order_stays_on(self):
        account = self.account()
        now = datetime.utcnow()
        # made first, delivered last: the delivery decides, not the number
        newest = self.delivered(account, at=now)
        older = self.delivered(account, at=now - timedelta(days=30))
        self.refund(older)
        self.db.refresh(account)
        self.assertTrue(account.enable)
        self.assertNotIn("acc10", self.text())
        self.refund(newest, request_id="refund-01")
        self.db.refresh(account)
        self.assertFalse(account.enable)

    def test_an_account_that_moved_to_someone_else_stays_on(self):
        account = self.account()
        order = self.delivered(account)
        account.user_id = 2
        self.db.commit()
        self.refund(order)
        self.db.refresh(account)
        self.assertTrue(account.enable)
        self.assertNotIn("acc10", self.text())

    def test_a_waiting_reserve_is_announced_and_one_in_delivery_blocks(self):
        account = self.account()
        order = self.delivered(account, at=datetime.utcnow() - timedelta(days=9))
        self.db.add(Order(id=50, user_id=1, account_id=10, status=PAID, total=0))
        self.db.commit()
        preview = commerce_router.preview_refund_order(order.id, self.db, BOSS)
        self.assertEqual(preview["starts_order_id"], 50)
        commerce.start_delivery(self.db, self.db.get(Order, 50))
        with self.assertRaises(OrderInDeliveryError):
            self.refund(order)
        self.assertBalance(0)
        self.assertEqual(self.rows(Order)[0].refunded_amount, 0)
        commerce.stop_delivery(self.db, 50)
        self.refund(order)
        self.db.refresh(account)
        self.assertFalse(account.enable)

    def test_lifting_a_ban_does_not_revive_a_refunded_service(self):
        account = self.account()
        order = self.delivered(account)
        account.enable, account.disabled_by_ban = False, True
        self.db.commit()
        self.refund(order)
        self.db.refresh(account)
        self.assertFalse(account.disabled_by_ban)
        self.assertFalse(account.enable)
        # it went off before: its removal date does not move
        self.assertEqual(account.modified_at, datetime(2026, 1, 1))

    def test_a_reserve_delivered_during_the_refund_keeps_its_service(self):
        account = self.account()
        order = self.delivered(account, at=datetime.utcnow() - timedelta(days=9))
        self.db.add(Order(id=50, user_id=1, account_id=10, status=PAID, total=0))
        self.db.commit()
        read = commerce.get_reserved_order

        def completed_just_before(db, account_id):
            reserve = db.get(Order, 50)
            reserve.status, reserve.delivery_started_at = COMPLETED, datetime.utcnow()
            db.flush()
            return read(db, account_id)

        with patch.object(commerce, "get_reserved_order", completed_just_before):
            self.refund(order)
        self.db.refresh(account)
        self.assertTrue(account.enable)

    def test_the_review_job_does_not_undo_a_refund_it_did_not_see(self):
        account = self.account()
        for banned, enable, mark in ((False, False, True), (True, True, False)):
            with self.subTest(banned=banned):
                self.user.banned = banned
                account.enable, account.disabled_by_ban = enable, mark
                self.db.commit()
                self.assertEqual(account.enable, enable)  # the job has read the row
                self.db.query(Account).update(  # and the refund turns it off
                    {"enable": False, "disabled_by_ban": False},
                    synchronize_session=False,
                )
                account_jobs._apply_or_lift_ban(self.db, account, {})
                self.db.refresh(account)
                self.assertEqual(
                    (account.enable, account.disabled_by_ban), (False, False)
                )

    def test_only_a_delivered_and_charged_order_is_refunded(self):
        self.pay(100000)
        order = self.order()
        with self.assertRaises(OrderStatusConflictError):
            self.refund(order)
        self.db.add(Order(id=60, user_id=1, status=COMPLETED, total=100000))
        self.db.commit()
        with self.assertRaises(RefundTooHighError):
            self.refund(self.db.get(Order, 60))
        self.assertBalance(0)

    def test_refunded_money_is_no_purchase(self):
        order = self.delivered()
        self.assertEqual(purchase_stats(self.db, 1), (1, 100000))
        self.refund(order, 40000, "refund-01")
        self.assertEqual(purchase_stats(self.db, 1), (1, 60000))
        self.assertTrue(_has_qualifying_order(self.db, 1))
        self.refund(order, 60000, "refund-02")
        self.assertEqual(purchase_stats(self.db, 1), (0, 0))
        self.assertFalse(_has_qualifying_order(self.db, 1))


class CodeReturnTest(OrderCase):
    def setUp(self):
        super().setUp()
        self.offer = DiscountOffer(
            id=1,
            name="o",
            kind=OfferKind.shared,
            discount_type=DiscountType.percent,
            discount_value=20,
            all_services=True,
            max_uses=1,
        )
        self.code = DiscountCode(id=1, offer_id=1, code="SAVE20")
        self.db.add_all([self.offer, self.code])
        self.db.commit()
        self.pay(200000)

    def buy(self):
        order = commerce.create_order(
            db=self.db,
            db_user=self.user,
            db_service=self.service(),
            order=OrderCreate(user_id=1, status=PAID),
            discount_code_id=1,
        )
        self.notice.reset_mock()
        return order

    def used(self):
        return self.rows(DiscountOffer)[0].used_count

    def test_a_canceled_order_gives_the_code_back_once(self):
        order = self.buy()
        with self.assertRaises(DiscountRefused):
            self.buy()
        commerce.cancel_order(self.db, order)
        self.assertBalance(200000)
        self.assertEqual(self.used(), 0)
        self.assertIn("SAVE20", self.text())
        self.assertIsNone(discount_service.return_use(self.db, order))
        self.assertEqual(self.used(), 0)
        results = discount_service.offer_results(self.db, self.offer)
        self.assertEqual((results["uses"], results["paid"]), (0, 0))
        self.assertEqual(discount_service.offer_uses(self.db, 1, 0, 10), ([], 0))
        self.assertEqual(len(self.rows(DiscountUse)), 1)  # kept as history
        self.buy()  # and it works again
        self.assertEqual(self.used(), 1)

    def test_an_ended_code_is_not_promised(self):
        order = self.buy()
        self.offer.ends_at = datetime.utcnow() - timedelta(minutes=1)
        self.db.commit()
        commerce.cancel_order(self.db, order)
        self.assertNotIn("SAVE20", self.text())
        with self.assertRaises(DiscountRefused):
            check_customer(self.db, self.offer, self.code, self.user, datetime.utcnow())

    def test_a_failed_cancel_keeps_the_code_used(self):
        order = self.buy()
        with patch.object(commerce, "create_transaction", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                commerce.cancel_order(self.db, order)
        self.assertEqual(self.used(), 1)
        self.assertIsNone(self.rows(DiscountUse)[0].returned_at)


if __name__ == "__main__":
    unittest.main()
