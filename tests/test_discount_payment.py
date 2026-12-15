from datetime import datetime, timedelta
from unittest import mock

from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from src.commerce import service as commerce_service
from src.commerce.exc import NoEnoughBalanceError, PriceChangedError
from src.commerce.models import Order, Transaction
from src.commerce.schemas import OrderCreate, OrderStatus
from src.discount import service as discount_service
from src.discount.exc import DiscountRefused
from src.discount.models import DiscountOffer, DiscountSavedCode, DiscountUse
from src.discount.rules import Quote, check_customer
from src.discount.schemas import DiscountReason as R
from src.discount.schemas import DiscountType
from tests.discount_db import NOW, DiscountTestCase


class PaymentCase(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.db.close()
        # same session flags as src.database.SessionLocal
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()
        self.user = self.make_user(balance=450_000)
        self.service = self.make_service(price=500_000)
        self.offer = self.make_offer()
        self.code = self.make_code(self.offer, "SAVE20AA")
        self.db.add(DiscountSavedCode(user_id=self.user.id, code_id=self.code.id))
        self.db.commit()

    def buy(self, user=None, code=None, service=None, **kwargs):
        user = user or self.user
        return commerce_service.create_order(
            db=self.db,
            db_user=user,
            db_service=service or self.service,
            order=OrderCreate(user_id=user.id, status=OrderStatus.paid),
            discount_code_id=(code or self.code).id,
            **kwargs,
        )

    def fresh(self, model, **where):
        with self.Session() as db:
            return db.query(model).filter_by(**where).all()

    def balance(self, user=None):
        return self.fresh(type(self.user), id=(user or self.user).id)[0].balance

    def used_count(self, offer=None):
        return self.fresh(DiscountOffer, id=(offer or self.offer).id)[0].used_count

    def assert_untouched(self, balance=450_000, used=0):
        self.assertEqual(self.balance(), balance)
        self.assertEqual(self.used_count(), used)
        self.assertEqual(len(self.fresh(DiscountUse)), used)
        self.assertEqual(len(self.fresh(Order)), used)


class TestPayWithCode(PaymentCase):
    def test_balance_between_both_prices_is_enough(self):
        order = self.buy()
        self.assertEqual(order.total - order.total_discount_amount, 400_000)
        self.assertEqual(self.balance(), 50_000)
        self.assertEqual(self.used_count(), 1)
        use = self.fresh(DiscountUse)[0]
        self.assertEqual(
            (
                use.gross,
                use.service_discount,
                use.code_discount,
                use.paid,
                use.first_purchase,
                use.user_id,
                use.order_id,
                use.code_id,
                use.offer_id,
            ),
            (
                500_000,
                0,
                100_000,
                400_000,
                True,
                self.user.id,
                order.id,
                self.code.id,
                self.offer.id,
            ),
        )
        self.assertEqual(self.fresh(DiscountSavedCode), [])

    def test_service_discount_comes_off_first(self):
        user = self.make_user(balance=1_000_000)
        service = self.make_service(price=500_000, discount=100_000)
        offer = self.make_offer(discount_value=10)
        code = self.make_code(offer, "TEN10PCT")
        self.db.commit()
        order = self.buy(user=user, code=code, service=service)
        self.assertEqual(order.total_discount_amount, 140_000)
        self.assertEqual(self.balance(user), 640_000)
        use = self.fresh(DiscountUse, offer_id=offer.id)[0]
        self.assertEqual(
            (use.service_discount, use.code_discount, use.paid),
            (100_000, 40_000, 360_000),
        )

    def test_not_enough_balance_restores_everything(self):
        self.db.get(type(self.user), self.user.id).balance = 399_999
        self.db.commit()
        with self.assertRaises(NoEnoughBalanceError):
            self.buy()
        self.assert_untouched(balance=399_999)
        self.assertEqual(len(self.fresh(DiscountSavedCode)), 1)

    def test_higher_price_than_shown_is_refused_with_a_code(self):
        with self.assertRaises(PriceChangedError) as caught:
            self.buy(max_payable=399_999)
        self.assertEqual(caught.exception.payable, 400_000)
        self.assert_untouched()
        self.assertEqual(len(self.fresh(DiscountSavedCode)), 1)

    def test_higher_price_than_shown_is_refused_without_a_code(self):
        user = self.make_user(balance=1_000_000)
        self.db.commit()
        with self.assertRaises(PriceChangedError):
            commerce_service.create_order(
                db=self.db,
                db_user=user,
                db_service=self.service,
                order=OrderCreate(user_id=user.id, status=OrderStatus.paid),
                max_payable=499_999,
            )
        self.assertEqual(self.balance(user), 1_000_000)
        self.assertEqual(self.fresh(Order), [])

    def test_lower_price_than_shown_is_accepted(self):
        self.buy(max_payable=450_000)
        self.assertEqual(self.balance(), 50_000)

    def test_exact_price_is_accepted(self):
        self.buy(max_payable=400_000)
        self.assertEqual(self.used_count(), 1)

    def test_code_ended_after_confirmation_is_refused(self):
        self.db.get(DiscountOffer, self.offer.id).ends_at = (
            datetime.utcnow() - timedelta(seconds=1)
        )
        self.db.commit()
        with self.assertRaises(DiscountRefused) as caught:
            self.buy()
        self.assertEqual(caught.exception.reason, R.ended)
        self.assert_untouched()
        self.assertEqual(len(self.fresh(DiscountSavedCode)), 1)

    def test_last_use_goes_to_one_customer(self):
        self.db.get(DiscountOffer, self.offer.id).max_uses = 1
        other = self.make_user(balance=450_000)
        self.db.commit()
        self.buy()
        with self.assertRaises(DiscountRefused) as caught:
            self.buy(user=other)
        self.assertEqual(caught.exception.reason, R.used_up)
        self.assertEqual(self.used_count(), 1)
        self.assertEqual(self.balance(other), 450_000)
        self.assertEqual(len(self.fresh(DiscountUse)), 1)

    def test_the_counter_update_has_the_last_word(self):
        # checks passed on an old read, but the counter is already at the limit
        self.db.get(DiscountOffer, self.offer.id).max_uses = 1
        self.db.get(DiscountOffer, self.offer.id).used_count = 1
        self.db.commit()
        with mock.patch.object(
            discount_service,
            "check_order",
            return_value=Quote(500_000, 0, 100_000, 400_000),
        ):
            with self.assertRaises(DiscountRefused) as caught:
                self.buy()
        self.assertEqual(caught.exception.reason, R.used_up)
        self.assertEqual(self.balance(), 450_000)
        self.assertEqual(self.used_count(), 1)
        self.assertEqual(self.fresh(DiscountUse), [])

    def test_second_use_by_same_customer_is_refused(self):
        self.db.get(type(self.user), self.user.id).balance = 2_000_000
        self.db.commit()
        self.buy()
        with self.assertRaises(DiscountRefused) as caught:
            self.buy()
        self.assertEqual(caught.exception.reason, R.already_used)
        self.assertEqual(self.balance(), 1_600_000)
        self.assertEqual(self.used_count(), 1)

    def test_fully_discounted_order(self):
        user = self.make_user(balance=0)
        offer = self.make_offer(discount_value=100)
        code = self.make_code(offer, "FREE1000")
        self.db.commit()
        order = self.buy(user=user, code=code)
        self.assertEqual(order.status, OrderStatus.paid)
        self.assertEqual(self.balance(user), 0)
        self.assertEqual(self.fresh(Transaction), [])
        use = self.fresh(DiscountUse, offer_id=offer.id)[0]
        self.assertEqual(
            (use.paid, use.code_discount, use.first_purchase), (0, 500_000, True)
        )
        # that order counts as a purchase, so a first-purchase offer is closed
        first_only = self.make_offer(max_purchases=0)
        with self.assertRaises(DiscountRefused) as caught:
            check_customer(
                self.db,
                first_only,
                self.make_code(first_only),
                user,
                NOW + timedelta(days=30),
            )
        self.assertEqual(caught.exception.reason, R.first_purchase_only)

    def test_error_during_debit_restores_the_counter(self):
        with mock.patch.object(
            commerce_service, "_process_order", side_effect=RuntimeError
        ):
            with self.assertRaises(RuntimeError):
                self.buy()
        self.assert_untouched()
        self.assertEqual(len(self.fresh(DiscountSavedCode)), 1)

    def test_refusal_carries_plain_values_after_rollback(self):
        offer = self.make_offer(min_balance=10**9)
        code = self.make_code(offer, "RICH5555")
        self.db.commit()
        with self.assertRaises(DiscountRefused) as caught:
            self.buy(code=code)
        self.db.close()
        self.assertEqual(caught.exception.reason, R.balance)
        self.assertEqual(caught.exception.offer.min_balance, 10**9)

    def test_channel_answer_is_passed_to_the_rules(self):
        offer = self.make_offer(channel="mychannel")
        code = self.make_code(offer, "CHAN2222")
        self.db.commit()
        with self.assertRaises(DiscountRefused) as caught:
            self.buy(code=code, channel_ok=None)
        self.assertEqual(caught.exception.reason, R.channel_unknown)
        self.buy(code=code, channel_ok=True)
        self.assertEqual(self.used_count(offer), 1)

    def test_a_code_needs_a_service(self):
        with self.assertRaises(DiscountRefused):
            commerce_service.create_order(
                db=self.db,
                db_user=self.user,
                db_service=None,
                order=OrderCreate(
                    user_id=self.user.id, status=OrderStatus.paid, total=500_000
                ),
                discount_code_id=self.code.id,
            )
        self.assert_untouched()


class TestWithoutCode(PaymentCase):
    def test_order_without_code_is_unchanged(self):
        self.db.get(type(self.user), self.user.id).balance = 600_000
        self.db.commit()
        statements = []

        def spy(conn, cursor, statement, *rest):
            statements.append(statement.lower())

        event.listen(self.engine, "before_cursor_execute", spy)
        try:
            order = commerce_service.create_order(
                db=self.db,
                db_user=self.user,
                db_service=self.service,
                order=OrderCreate(user_id=self.user.id, status=OrderStatus.paid),
            )
        finally:
            event.remove(self.engine, "before_cursor_execute", spy)
        self.assertEqual((order.total, order.total_discount_amount), (500_000, 0))
        self.assertEqual(self.balance(), 100_000)
        self.assertEqual([t.amount for t in self.fresh(Transaction)], [-500_000])
        self.assertEqual(self.fresh(DiscountUse), [])
        self.assertEqual(len(self.fresh(DiscountSavedCode)), 1)
        self.assertFalse(
            [
                s
                for s in statements
                if any(
                    t in s
                    for t in (
                        "discount_offer",
                        "discount_code",
                        "discount_use",
                        "discount_saved",
                    )
                )
            ]
        )
