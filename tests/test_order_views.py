"""Phase 4: a new order costs the same however it is created, and the list and
the details page show what was really charged."""

from datetime import datetime, timedelta

from fastapi import HTTPException
from pydantic import ValidationError

import src.commerce.router as commerce_router
import src.commerce.service as commerce
from src.commerce.exc import InvalidDiscountError, PriceChangedError
from src.commerce.models import Order, Payment, PaymentAccount, service_host_zone
from src.commerce.schemas import (
    OrderCreate,
    OrderDetailsResponse,
    OrderRefund,
    OrdersResponse,
    OrderStatus,
    PaymentWithOrderCreate,
)
from src.database import Base
from src.discount.models import DiscountCode, DiscountOffer, DiscountUse
from src.discount.schemas import DiscountType, OfferKind
from src.hosts.models import HostZone
from src.users.models import User
from tests.test_ledger_corrections import BOSS
from tests.test_order_handling import COMPLETED, OPEN, PAID, OrderCase


class PriceTest(OrderCase):
    # price, plan discount, fixed discount, percent, what the customer pays;
    # panel/src/pages/payments/add_edit/discountUtils.test.js has the same rows
    CASES = [
        (100000, 0, 0, 0, 100000),
        (100000, 10000, 5000, 0, 85000),
        (100000, 10000, 5000, 10, 76500),
        (50, 0, 0, 5, 47),  # 2.5 off: half up on both sides
        (150, 0, 0, 5, 142),  # 7.5 off
        (99999, 0, 1, 33.3, 66699),
        (100000, 250000, 0, 0, 0),  # a plan discounted below zero is free
        (100000, 0, 100000, 50, 0),
        (100000, 0, 0, 100, 0),
    ]

    def both(self, service=None, status=OPEN, **fields):
        """The same input through both ways: from Orders and with a payment."""
        orders = []
        for create in (
            lambda: commerce.create_order(
                self.db,
                self.user,
                OrderCreate(user_id=1, status=status, **fields),
                db_service=service,
            ),
            lambda: commerce.create_payment_with_order(
                self.db,
                self.user,
                PaymentWithOrderCreate(user_id=1, order_status=status, **fields),
                db_service=service,
            )[1],
        ):
            order = create()
            orders.append(
                (
                    order.total,
                    order.total_discount_amount,
                    order.duration,
                    order.data_limit,
                )
            )
            order.status = OrderStatus.canceled  # one open order per customer
            self.db.commit()
        self.assertEqual(orders[0], orders[1])
        return orders[0]

    def test_a_plan_costs_the_same_both_ways(self):
        plan = self.service(2)
        for price, plan_discount, fixed, percent, pays in self.CASES:
            with self.subTest(price=price, percent=percent, fixed=fixed):
                plan.price, plan.discount = price, plan_discount
                self.db.commit()
                total, discount, duration, _ = self.both(
                    plan, extra_discount=fixed, discount_percent=percent
                )
                self.assertEqual((total, total - discount, duration), (price, pays, 60))

    def test_a_typed_price_costs_the_same_both_ways(self):
        self.assertEqual(
            self.both(
                total=80000,
                total_discount_amount=10000,
                extra_discount=20000,
                discount_percent=50,
                duration=7,
                data_limit=3,
            ),
            (80000, 55000, 7, 3),
        )

    def test_too_large_a_discount_is_refused_both_ways(self):
        for create in (
            lambda: commerce.create_order(
                self.db,
                self.user,
                OrderCreate(user_id=1, extra_discount=100001),
                db_service=self.service(),
            ),
            lambda: commerce.create_payment_with_order(
                self.db,
                self.user,
                PaymentWithOrderCreate(user_id=1, extra_discount=100001),
                db_service=self.service(),
            ),
        ):
            with self.assertRaises(InvalidDiscountError):
                create()
        self.assertEqual((self.rows(Order), self.rows(Payment)), ([], []))
        self.assertBalance(0)
        with self.assertRaises(ValidationError):
            OrderCreate(user_id=1, discount_percent=101)

    def test_a_price_that_changed_since_the_form_was_opened_is_refused(self):
        self.credit(500000)
        self.service().price = 150000
        self.db.commit()
        for create, schema in (
            (commerce.create_order, OrderCreate),
            (commerce.create_payment_with_order, PaymentWithOrderCreate),
        ):
            with self.subTest(schema), self.assertRaises(PriceChangedError):
                create(
                    self.db,
                    self.user,
                    schema(user_id=1, status=PAID, price=100000),
                    db_service=self.service(),
                )
        self.assertEqual((self.rows(Order), self.rows(Payment)), ([], []))
        self.assertBalance(500000)

    def test_the_percent_is_what_is_charged(self):
        self.credit(60000)
        order = commerce.create_order(
            self.db,
            self.user,
            OrderCreate(
                user_id=1, status=PAID, extra_discount=20000, discount_percent=25
            ),
            db_service=self.service(),
        )
        self.assertEqual(commerce.order_price(order), 60000)
        self.assertBalance(0)


class ViewCase(OrderCase):
    def setUp(self):
        super().setUp()
        # the answer names the servers of the order's plan
        Base.metadata.create_all(
            self.engine, tables=[HostZone.__table__, service_host_zone]
        )
        self.service().data_limit = 0
        self.db.commit()


class ListTest(ViewCase):
    def list(self, **fields):
        page = commerce_router.get_orders(
            db=self.db, admin=BOSS, sort="-modified", **fields
        )
        return OrdersResponse(**page)

    def found(self, q):
        return [order.id for order in self.list(q=q).orders]

    def test_paid_is_what_was_charged_less_what_went_back(self):
        self.credit(300000)
        self.account()
        done, reserve = self.order(PAID), self.order(PAID)
        done.status, done.account_id = COMPLETED, 10
        self.db.commit()
        commerce.refund_order(
            self.db,
            done,
            OrderRefund(amount=30000, reason="slow", request_id="refund-0"),
            "boss",
        )
        commerce.cancel_order(self.db, reserve, "boss", "asked")
        unpaid = self.order(OPEN)
        # money in the balance for this order, but the order is not paid with it
        self.db.add(Payment(user_id=1, order_id=unpaid.id, total=5, status="paid"))
        self.db.commit()
        paid = {order.id: order.paid_amount for order in self.list().orders}
        self.assertEqual(paid, {done.id: 70000, reserve.id: 0, unpaid.id: 0})

    def test_search_by_customer_service_and_account(self):
        self.db.add(
            User(
                id=2,
                username="other",
                first_name="Sara",
                last_name="Karimi",
                phone_number="0912",
                telegram_username="sk",
            )
        )
        self.account(20, user_id=2)
        self.db.add_all(
            [
                Order(id=501, user_id=1, service_id=1, status=COMPLETED, total=1),
                Order(
                    id=502,
                    user_id=2,
                    service_id=2,
                    account_id=20,
                    status=COMPLETED,
                    total=1,
                ),
                # old rows without a customer, plan or account
                Order(id=912, status=COMPLETED, total=1),
            ]
        )
        self.db.commit()
        for q, ids in (
            ("sara karimi", [502]),
            (" Karimi ", [502]),
            ("sk", [502]),
            ("acc20", [502]),
            ("silver", [502]),
            ("gold", [501]),
            ("ali", [501]),
            ("501", [501]),
            ("nobody", []),
        ):
            with self.subTest(q):
                self.assertEqual(self.found(q), ids)
        # 912 is in the phone number of 502, which changed last
        self.db.get(Order, 502).modified_at = datetime.utcnow() + timedelta(days=1)
        self.db.commit()
        self.assertEqual(self.found("912"), [912, 502])


class DetailsTest(ViewCase):
    def details(self, order_id):
        return OrderDetailsResponse(
            **commerce_router.get_details_of_order(order_id, db=self.db, admin=BOSS)
        )

    def test_everything_about_one_order_and_nothing_of_another(self):
        _, order = commerce.create_payment_with_order(
            self.db,
            self.user,
            PaymentWithOrderCreate(user_id=1, service_id=1),
            db_payment_account=self.db.get(PaymentAccount, 5),
            db_service=self.service(),
            admin="boss",
        )
        self.pay()
        other = self.order(PAID)
        payment = self.rows(Payment)[0]
        commerce.reverse_payment(
            self.db, self.db.get(Payment, payment.id), "boss", "bounced <1>"
        )
        commerce.cancel_order(self.db, order, "boss", "asked")

        details = self.details(order.id)
        self.assertEqual([row.id for row in details.payments], [payment.id])
        self.assertEqual(details.payments[0].card_number, "1")
        self.assertEqual(
            sorted(row.amount for row in details.transactions),
            [-100000, -100000, 100000, 100000],
        )
        self.assertIn("bounced <1>", [row.reason for row in details.transactions])
        self.assertEqual({row.created_by for row in details.transactions}, {"boss"})
        self.assertEqual(details.order.paid_amount, 0)
        self.assertIsNone(details.code)
        self.assertEqual(self.details(other.id).order.paid_amount, 100000)
        self.assertEqual(len(self.details(other.id).transactions), 1)

    def test_the_code_and_an_order_without_a_customer(self):
        self.db.add(Order(id=9, status=COMPLETED, total=1))
        self.db.add(
            DiscountOffer(
                id=1,
                name="N",
                kind=OfferKind.shared,
                discount_type=DiscountType.fixed,
                discount_value=10,
            )
        )
        self.db.add(DiscountCode(id=1, offer_id=1, code="NEW10"))
        self.db.add(
            DiscountUse(
                offer_id=1,
                code_id=1,
                order_id=9,
                gross=1,
                service_discount=0,
                code_discount=10,
                paid=0,
                first_purchase=True,
            )
        )
        self.db.commit()
        details = self.details(9)
        self.assertEqual((details.code.code, details.code.amount), ("NEW10", 10))
        self.assertEqual((details.payments, details.transactions), ([], []))

    def test_a_missing_order_is_not_found(self):
        with self.assertRaises(HTTPException) as caught:
            self.details(404)
        self.assertEqual(caught.exception.status_code, 404)
