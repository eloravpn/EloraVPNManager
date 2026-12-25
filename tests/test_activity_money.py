import json
from datetime import datetime, timedelta
from uuid import UUID
from unittest.mock import patch

from sqlalchemy import func

from src.database import Base

import src.activity.service as activity
import src.club.service as club_service
import src.commerce.service as commerce
from src import config
from src.accounts.models import Account
from src.activity.actor import acting
from src.activity.models import ActivityLog
from src.club.schemas import ClubScoreCreate
from src.commerce.exc import (
    DuplicateRequestError,
    NoEnoughBalanceError,
    ReserveAlreadyExistsError,
)
from src.commerce.models import Order, Payment, PaymentAccount, Service
from src.commerce.schemas import (
    OrderCreate,
    OrderModify,
    OrderPay,
    OrderRefund,
    OrderStatus,
    PaymentAccountCreate,
    PaymentAccountModify,
    PaymentCreate,
    PaymentModify,
    PaymentStatus,
    PaymentWithOrderCreate,
    ServiceCreate,
    TransactionType,
)
from src.telegram import utils
from tests import test_ledger_corrections

PRICE = 100_000
CARD = dict(
    card_number="6037991234567890",
    account_number="0201234567",
    shaba="IR120170000000201234567",
    owner_name="Zahra",
    owner_family="Owneri",
    bank_name="Melli",
)


class MoneyCase(test_ledger_corrections.LedgerCase):
    def setUp(self):
        super().setUp()
        tables = Base.metadata.tables
        Base.metadata.create_all(
            self.engine, tables=[tables["host_zone"], tables["service_host_zone"]]
        )
        self.credit(1_000_000)
        self.new()

    def entries(self):
        with self.Session() as db:
            return db.query(ActivityLog).order_by(ActivityLog.id).all()

    def new(self):
        """The entries since the last call."""
        rows = self.entries()[getattr(self, "seen", 0) :]
        self.seen = getattr(self, "seen", 0) + len(rows)
        return rows

    def assertLogged(self, *expected):
        """(action, order, payment, account, amount) of each new entry, in any order."""
        rows = self.new()
        got = [
            (r.action, r.order_id, r.payment_id, r.account_id, r.amount) for r in rows
        ]
        self.assertCountEqual(got, expected)
        for row in rows:
            self.assertTrue(row.summary)
        return rows

    def account(self, id=9, enable=True):
        self.db.add(
            Account(
                id=id,
                user_id=1,
                host_zone_id=1,
                uuid=str(UUID(int=id)),
                email=f"a{id}@x",
                enable=enable,
                data_limit=1,
                expired_at=datetime.utcnow() + timedelta(days=5),
            )
        )
        self.db.commit()
        return self.db.get(Account, id)

    def payment(self, status=PaymentStatus.pending, total=PRICE):
        return commerce.create_payment(
            self.db,
            db_user=self.user,
            payment=PaymentCreate(user_id=1, total=total, status=status),
            db_payment_account=self.db.get(PaymentAccount, 5),
            admin="boss",
        )

    def edit_payment(self, payment, **fields):
        data = dict(
            total=payment.total,
            status=payment.status,
            method=payment.method,
            paid_at=payment.paid_at,
            verify=payment.verify,
            payment_account_id=payment.payment_account_id,
        )
        return commerce.update_payment(
            self.db, payment, PaymentModify(**{**data, **fields}), admin="boss"
        )

    def edit_order(self, order, **fields):
        data = dict(
            status=order.status,
            account_id=order.account_id,
            total_discount_amount=order.total_discount_amount,
        )
        return commerce.update_order(
            self.db,
            order,
            OrderModify(**{**data, **fields}),
            db_service=self.db.get(Service, 1),
        )


class OrderEntriesTest(MoneyCase):
    def test_new_orders(self):
        with acting("admin", "boss"):
            paid = self.order()
        (row,) = self.assertLogged(("order.paid", paid.id, None, None, -PRICE))
        self.assertEqual(row.summary, f"Order {paid.id} paid, <Gold>, 100,000")
        self.assertEqual(
            (row.user_id, row.user_name, row.actor_name), (1, "Ali", "boss")
        )
        unpaid = self.order(OrderStatus.open)
        self.assertLogged(("order.created", unpaid.id, None, None, None))

    def test_a_free_order_is_paid_too(self):
        self.db.get(Service, 1).price = 0
        self.db.commit()
        with patch.object(config, "TEST_SERVICE_ID", 1):
            order = self.order()
        (row,) = self.assertLogged(("order.paid", order.id, None, None, None))
        self.assertIn("free test", row.summary)

    def test_edit(self):
        order = self.order(OrderStatus.open)
        self.new()
        self.edit_order(order, total_discount_amount=10)
        (row,) = self.assertLogged(("order.edited", order.id, None, None, None))
        self.assertEqual(row.details, {"changed": {"total_discount_amount": [0, 10]}})
        self.edit_order(order)
        self.assertLogged()

    def test_edits_are_still_saved(self):
        order = self.order(OrderStatus.open)
        self.edit_order(order, total_discount_amount=10)
        payment = self.payment()
        self.edit_payment(payment, total=7, verify=False)
        with self.Session() as db:
            self.assertEqual(db.get(Order, order.id).total_discount_amount, 10)
            stored = db.get(Payment, payment.id)
            self.assertEqual((stored.total, stored.verify), (7, False))

    def test_pay(self):
        order = self.order(OrderStatus.open)
        self.new()
        commerce.pay_order(self.db, order, OrderPay(price=PRICE, amount=PRICE + 5))
        payment = self.db.query(Payment).one()
        self.assertLogged(
            ("payment.paid", order.id, payment.id, None, PRICE + 5),
            ("order.paid", order.id, None, None, -PRICE),
        )

    def test_payment_with_order(self):
        for status, order_status, actions, amounts in (
            (
                PaymentStatus.paid,
                OrderStatus.paid,
                ("payment.paid", "order.paid"),
                (PRICE, -PRICE),
            ),
            (
                PaymentStatus.pending,
                OrderStatus.pending,
                ("payment.created", "order.created"),
                (None, None),
            ),
        ):
            with self.subTest(status):
                payment, order = commerce.create_payment_with_order(
                    self.db,
                    self.user,
                    PaymentWithOrderCreate(
                        user_id=1, status=status, order_status=order_status
                    ),
                    db_service=self.db.get(Service, 1),
                )
                self.assertLogged(
                    (actions[0], order.id, payment.id, None, amounts[0]),
                    (actions[1], order.id, None, None, amounts[1]),
                )

    def test_complete(self):
        account, order = self.account(), self.order()
        self.new()
        commerce.complete_order(self.db, order, account, by_hand=True, admin="boss")
        (row,) = self.assertLogged(("order.completed", order.id, None, 9, None))
        self.assertEqual(row.details, {"by_hand": True})

    def test_cancel(self):
        paid = self.order()
        unpaid = self.order(OrderStatus.open)
        self.new()
        commerce.cancel_order(self.db, paid, admin="boss", reason="no stock")
        (row,) = self.assertLogged(("order.canceled", paid.id, None, None, PRICE))
        self.assertEqual(row.details, {"reason": "no stock"})
        commerce.cancel_order(self.db, unpaid)
        self.assertLogged(("order.canceled", unpaid.id, None, None, None))

    def test_refund(self):
        for id, enable in ((9, True), (10, False)):
            with self.subTest(enable=enable):
                account, order = self.account(id), self.order()
                commerce.complete_order(self.db, order, account, by_hand=True)
                account.enable = enable
                self.db.commit()
                self.new()
                commerce.refund_order(
                    self.db,
                    order,
                    OrderRefund(
                        amount=PRICE, reason="sorry", request_id=f"request-r{id}"
                    ),
                    admin="boss",
                )
                expected = [("order.refunded", order.id, None, id, PRICE)]
                if enable:
                    expected.append(("account.disabled", order.id, None, id, None))
                self.assertLogged(*expected)


class PaymentEntriesTest(MoneyCase):
    def test_created_edited_and_paid(self):
        payment = self.payment()
        self.assertLogged(("payment.created", None, payment.id, None, None))
        self.edit_payment(payment)
        self.assertLogged()
        self.edit_payment(payment, total=7)
        (row,) = self.assertLogged(("payment.edited", None, payment.id, None, None))
        self.assertEqual(row.details, {"changed": {"total": [PRICE, 7]}})
        self.edit_payment(payment, status=PaymentStatus.paid)
        self.assertLogged(("payment.paid", None, payment.id, None, 7))

    def test_paid_at_once_and_canceled(self):
        payment = self.payment(PaymentStatus.paid)
        self.assertLogged(("payment.paid", None, payment.id, None, PRICE))
        payment = self.payment()
        self.new()
        self.edit_payment(payment, status=PaymentStatus.canceled)
        self.assertLogged(("payment.canceled", None, payment.id, None, None))

    def test_verify(self):
        payment = self.payment(PaymentStatus.paid)
        commerce.set_payment_verify(self.db, payment, False, "boss")
        self.new()
        for _ in range(2):
            commerce.set_payment_verify(self.db, payment, True, "boss")
        self.assertLogged(("payment.verified", None, payment.id, None, None))
        commerce.set_payment_verify(self.db, payment, False, "boss")
        self.assertLogged(("payment.unverified", None, payment.id, None, None))

    def test_the_first_confirmation_of_a_bot_topup_counts(self):
        # verify is on from the start, but nobody has looked at it
        payment = self.payment()
        payment.verified_by = payment.verified_at = None
        self.db.commit()
        self.new()
        commerce.set_payment_verify(self.db, payment, True, "boss")
        self.assertLogged(("payment.verified", None, payment.id, None, None))

    def test_reverse_takes_the_bonus_too(self):
        payment = self.pay(200_000, bonus=20_000)
        self.new()
        commerce.reverse_payment(self.db, payment, admin="boss", reason="fake")
        (row,) = self.assertLogged(
            ("payment.reversed", None, payment.id, None, -220_000)
        )
        self.assertEqual(row.details, {"reason": "fake"})


class BalanceEntriesTest(MoneyCase):
    def test_by_hand_and_club(self):
        self.credit(-5, "request-1")
        (row,) = self.assertLogged(("balance.adjusted", None, None, None, -5))
        self.assertEqual(row.details, {"reason": "a <b>"})
        self.credit(6, "request-2", type=TransactionType.bonus)
        self.assertLogged(("balance.bonus", None, None, None, 6))
        with patch.object(config, "CLUB_SCORE_PRICE", 10):
            club_service.create_score(
                self.db,
                self.user,
                ClubScoreCreate(
                    unique_id="u", campaign_key="invite", score=3, description="d"
                ),
            )
        (row,) = self.assertLogged(("balance.reward", None, None, None, 30))
        self.assertEqual(row.details, {"campaign": "invite"})

    def test_duplicate_request_still_says_so(self):
        self.credit(5, "request-1")
        with self.assertRaises(DuplicateRequestError):
            self.credit(5, "request-1")
        self.assertLogged(("balance.adjusted", None, None, None, 5))

    def test_a_refused_action_leaves_no_event(self):
        self.credit(-999_999, "request-1")
        self.new()
        with self.assertRaises(NoEnoughBalanceError):
            self.order()
        order = self.order(OrderStatus.open)
        self.new()
        with self.assertRaises(NoEnoughBalanceError):
            commerce.pay_order(self.db, order, OrderPay(price=PRICE))
        self.db.commit()  # nothing may be left waiting in the session either
        self.assertLogged()

    def test_second_reserve_still_says_so(self):
        account = self.account()

        def reserve():
            return commerce.create_order(
                db=self.db,
                db_user=self.user,
                db_account=account,
                db_service=self.db.get(Service, 1),
                order=OrderCreate(user_id=1, status=OrderStatus.paid),
            )

        order = reserve()
        self.assertLogged(("order.paid", order.id, None, 9, -PRICE))
        with self.assertRaises(ReserveAlreadyExistsError):
            reserve()
        # the database refuses it as well, when two arrive together
        with patch.object(commerce, "_validate_order"):
            with self.assertRaises(ReserveAlreadyExistsError):
                reserve()
        self.assertLogged()

    def test_balance_equals_logged_amounts(self):
        order = self.order()
        commerce.cancel_order(self.db, order)
        payment = self.payment(PaymentStatus.paid)
        self.order()
        commerce.reverse_payment(self.db, payment, admin="boss", reason="fake")
        account, order = self.account(), self.order()
        commerce.complete_order(self.db, order, account, by_hand=True)
        commerce.refund_order(
            self.db,
            order,
            OrderRefund(amount=30, reason="part", request_id="request-part"),
            admin="boss",
        )
        with self.Session() as db:
            logged = db.query(func.sum(ActivityLog.amount)).scalar()
        self.assertBalance(logged)


class ShopEntriesTest(MoneyCase):
    def test_services(self):
        data = dict(name="Silver", price=5, host_zone_ids=[])
        service = commerce.create_service(self.db, ServiceCreate(**data))
        commerce.update_service(self.db, service, ServiceCreate(**data))
        commerce.update_service(self.db, service, ServiceCreate(**{**data, "price": 6}))
        commerce.remove_service(self.db, service)
        rows = self.assertLogged(
            *[(f"service.{a}", *[None] * 4) for a in ("created", "edited", "deleted")]
        )
        self.assertEqual(rows[0].details, {"service_id": service.id})
        self.assertEqual(rows[1].details["changed"], {"price": [5, 6]})

    def test_a_new_owner_of_a_payment_account(self):
        account = commerce.create_payment_account(
            self.db, PaymentAccountCreate(user_id=1, **CARD), self.user
        )
        commerce.update_payment_account(
            self.db, account, PaymentAccountModify(**CARD, user_id=2)
        )
        row = self.entries()[-1]
        self.assertEqual(row.details["changed"], {"user_id": [1, 2]})

    def test_no_card_number_in_any_row(self):
        account = commerce.create_payment_account(
            self.db, PaymentAccountCreate(user_id=1, **CARD), self.user
        )
        commerce.update_payment_account(
            self.db, account, PaymentAccountModify(**{**CARD, "owner_name": "Mina"})
        )
        commerce.remove_payment_account(self.db, account)
        rows = self.assertLogged(
            *[
                (f"payment_account.{a}", *[None] * 4)
                for a in ("created", "edited", "deleted")
            ]
        )
        self.assertEqual(rows[1].details["also_changed"], ["owner_name"])
        for row in rows:
            text = f"{row.summary} {json.dumps(row.details)} {row.search_text}".lower()
            self.assertIn("melli", text)
            for key in ("card_number", "account_number", "shaba", "owner_family"):
                self.assertNotIn(CARD[key].lower(), text)
            self.assertNotIn("zahra", text)
            self.assertNotIn("mina", text)


class RefusedPurchaseTest(MoneyCase):
    def setUp(self):
        super().setUp()
        self.user.telegram_chat_id = 111
        self.db.commit()
        for module in (utils, activity):
            patcher = patch.object(module, "GetDB", self.Session)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_refused_purchase_in_the_bot(self):
        self.credit(-999_999, "request-1")
        self.new()
        with self.assertRaises(NoEnoughBalanceError):
            utils.place_paid_order(111, 0, 1, PRICE)
        (row,) = self.assertLogged(("order.refused", None, None, None, None))
        self.assertEqual((row.result, row.user_id), ("refused", 1))
        self.assertEqual(
            row.details, {"reason": "NoEnoughBalanceError", "service_id": 1}
        )

    def test_crashed_purchase_in_the_bot(self):
        with patch.object(utils, "_place_paid_order", side_effect=KeyError("private")):
            with self.assertRaises(KeyError):
                utils.place_paid_order(111, 0, 1, PRICE)
        (row,) = self.assertLogged(("order.failed", None, None, None, None))
        self.assertEqual((row.result, row.user_id), ("failed", 1))
        self.assertEqual(row.details, {"reason": "KeyError", "service_id": 1})

    def test_a_purchase_that_works_is_not_refused(self):
        order = utils.place_paid_order(111, 0, 1, PRICE)
        self.assertLogged(("order.paid", order.id, None, None, -PRICE))
