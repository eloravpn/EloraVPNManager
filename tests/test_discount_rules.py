from datetime import timedelta

from src.commerce.schemas import OrderStatus
from src.discount.exc import DiscountRefused
from src.discount.models import DiscountOffer
from src.discount.rules import (
    check_customer,
    check_order,
    code_discount,
    purchase_stats,
)
from src.discount.schemas import DiscountReason as R
from src.discount.schemas import DiscountType
from tests.discount_db import NOW, DiscountTestCase

DAY = timedelta(days=1)


def percent(value, cap=None):
    return DiscountOffer(
        discount_type=DiscountType.percent, discount_value=value, max_discount=cap
    )


def fixed(value):
    return DiscountOffer(discount_type=DiscountType.fixed, discount_value=value)


class TestCodeDiscount(DiscountTestCase):
    def test_amounts(self):
        self.assertEqual(code_discount(percent(20), 500_000), 100_000)
        self.assertEqual(code_discount(percent(20, cap=50_000), 500_000), 50_000)
        self.assertEqual(code_discount(percent(33), 100), 33)
        self.assertEqual(code_discount(percent(15), 99), 14)  # floor
        self.assertEqual(code_discount(percent(100), 500_000), 500_000)
        self.assertEqual(code_discount(fixed(600_000), 500_000), 500_000)
        self.assertEqual(code_discount(fixed(50_000), 0), 0)


class TestRules(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(balance=100_000)
        self.service = self.make_service()

    def reason(self, offer, code=None, user=None, service=None, channel_ok=None):
        code = code or self.make_code(offer)
        try:
            check_order(
                self.db,
                offer,
                code,
                user or self.user,
                service or self.service,
                channel_ok,
                NOW,
            )
        except DiscountRefused as error:
            return error.reason
        return None

    def test_a_good_code_gives_a_quote(self):
        offer = self.make_offer()
        quote = check_order(
            self.db, offer, self.make_code(offer), self.user, self.service, None, NOW
        )
        self.assertEqual(
            (quote.gross, quote.service_discount, quote.code_discount, quote.payable),
            (500_000, 0, 100_000, 400_000),
        )

    def test_quote_takes_the_service_discount_off_first(self):
        service = self.make_service(discount=100_000)
        offer = self.make_offer(discount_value=10)
        quote = check_order(
            self.db, offer, self.make_code(offer), self.user, service, None, NOW
        )
        self.assertEqual(
            (quote.gross, quote.service_discount, quote.code_discount, quote.payable),
            (500_000, 100_000, 40_000, 360_000),
        )

    def test_not_found_for_someone_elses_personal_code(self):
        other = self.make_user()
        offer = self.make_offer(kind="personal")
        code = self.make_code(offer, user=other)
        self.assertEqual(self.reason(offer, code), R.not_found)

    def test_not_found_for_a_personal_code_without_a_customer(self):
        offer = self.make_offer(kind="personal")
        self.assertEqual(self.reason(offer, self.make_code(offer)), R.not_found)

    def test_paused(self):
        self.assertEqual(self.reason(self.make_offer(active=False)), R.paused)

    def test_not_started_and_start_moment(self):
        self.assertEqual(
            self.reason(self.make_offer(starts_at=NOW + DAY)), R.not_started
        )
        self.assertIsNone(self.reason(self.make_offer(starts_at=NOW)))

    def test_ended_is_exclusive(self):
        self.assertEqual(self.reason(self.make_offer(ends_at=NOW)), R.ended)
        self.assertIsNone(
            self.reason(self.make_offer(ends_at=NOW + timedelta(seconds=1)))
        )

    def test_code_expiry_is_exclusive(self):
        offer = self.make_offer(kind="personal")
        expired = self.make_code(offer, "AAAA1111", self.user, expires_at=NOW)
        self.assertEqual(self.reason(offer, expired), R.ended)
        fine = self.make_code(
            offer, "BBBB2222", self.user, expires_at=NOW + timedelta(seconds=1)
        )
        self.assertIsNone(self.reason(offer, fine))

    def test_used_up(self):
        self.assertEqual(
            self.reason(self.make_offer(max_uses=5, used_count=5)), R.used_up
        )
        self.assertIsNone(self.reason(self.make_offer(max_uses=5, used_count=4)))

    def test_already_used_shared(self):
        offer = self.make_offer(max_uses_per_user=2)
        code = self.make_code(offer)
        self.make_use(offer, code, self.user)
        self.assertIsNone(self.reason(offer, code))
        self.make_use(offer, code, self.user)
        self.assertEqual(self.reason(offer, code), R.already_used)
        # another customer is not affected
        self.assertIsNone(self.reason(offer, code, user=self.make_user()))

    def test_personal_code_works_once_whatever_the_offer_says(self):
        offer = self.make_offer(kind="personal", max_uses_per_user=5)
        code = self.make_code(offer, user=self.user)
        self.assertIsNone(self.reason(offer, code))
        self.make_use(offer, code, self.user)
        self.assertEqual(self.reason(offer, code), R.already_used)

    def test_wrong_service(self):
        listed = self.make_service()
        offer = self.make_offer(services=[listed])
        self.assertEqual(self.reason(offer), R.wrong_service)
        self.assertIsNone(self.reason(offer, service=listed))

    def test_an_offer_whose_last_service_is_gone_matches_nothing(self):
        offer = self.make_offer(services=[], all_services=False)
        self.assertEqual(self.reason(offer), R.wrong_service)

    def test_free_service(self):
        service = self.make_service(price=100_000, discount=100_000)
        self.assertEqual(
            self.reason(self.make_offer(), service=service), R.free_service
        )

    def test_not_with_service_discount(self):
        service = self.make_service(discount=10_000)
        offer = self.make_offer(stacks_with_service_discount=False)
        self.assertEqual(
            self.reason(offer, service=service), R.not_with_service_discount
        )
        self.assertIsNone(self.reason(offer))

    def _reason_with(self, field, value):
        self._seq += 1
        offer = self.make_offer(**{field: value})
        code = self.make_code(offer, f"CODE{self._seq:04d}")
        return self.reason(offer, code)

    def test_order_amount_edges(self):
        # base is 500_000
        self.assertIsNone(self._reason_with("min_order_amount", 500_000))
        self.assertEqual(
            self._reason_with("min_order_amount", 500_001), R.order_too_low
        )
        self.assertIsNone(self._reason_with("max_order_amount", 500_000))
        self.assertEqual(
            self._reason_with("max_order_amount", 499_999), R.order_too_high
        )

    def test_order_amount_is_compared_with_the_price_after_service_discount(self):
        service = self.make_service(discount=100_000)  # base 400_000
        offer = self.make_offer(max_order_amount=400_000)
        self.assertIsNone(self.reason(offer, service=service))
        offer = self.make_offer(min_order_amount=400_001)
        self.assertEqual(self.reason(offer, service=service), R.order_too_low)

    def test_balance_edges(self):
        # balance is 100_000
        self.assertIsNone(self._reason_with("min_balance", 100_000))
        self.assertEqual(self._reason_with("min_balance", 100_001), R.balance)
        self.assertIsNone(self._reason_with("max_balance", 100_000))
        self.assertEqual(self._reason_with("max_balance", 99_999), R.balance)

    def test_null_balance_counts_as_zero(self):
        user = self.make_user()
        user.balance = None
        self.assertIsNone(self.reason(self.make_offer(max_balance=0), user=user))
        self.assertEqual(
            self.reason(self.make_offer(min_balance=1), user=user), R.balance
        )

    def test_member_days_edges(self):
        # the customer joined 100 days ago
        self.assertIsNone(self._reason_with("min_member_days", 100))
        self.assertEqual(self._reason_with("min_member_days", 101), R.member_days)
        self.assertIsNone(self._reason_with("max_member_days", 100))
        self.assertEqual(self._reason_with("max_member_days", 99), R.member_days)

    def test_member_days_rule_fails_without_a_join_date(self):
        user = self.make_user()
        user.created_at = None
        self.assertEqual(
            self.reason(self.make_offer(min_member_days=0), user=user), R.member_days
        )
        self.assertIsNone(self.reason(self.make_offer(), user=user))

    def test_purchase_count_edges(self):
        for _ in range(2):
            self.make_order(self.user)
        self.assertIsNone(self._reason_with("min_purchases", 2))
        self.assertEqual(self._reason_with("min_purchases", 3), R.purchase_count)
        self.assertIsNone(self._reason_with("max_purchases", 2))
        self.assertEqual(self._reason_with("max_purchases", 1), R.purchase_count)

    def test_first_purchase_only(self):
        self.assertIsNone(self._reason_with("max_purchases", 0))
        self.make_order(self.user)
        self.assertEqual(self._reason_with("max_purchases", 0), R.first_purchase_only)

    def test_total_spent_edges(self):
        self.make_order(self.user, total=300_000, discount=50_000)  # paid 250_000
        self.assertIsNone(self._reason_with("min_total_spent", 250_000))
        self.assertEqual(self._reason_with("min_total_spent", 250_001), R.total_spent)
        self.assertIsNone(self._reason_with("max_total_spent", 250_000))
        self.assertEqual(self._reason_with("max_total_spent", 249_999), R.total_spent)

    def test_channel(self):
        offer = self.make_offer(channel="mychannel")
        self.assertIsNone(self.reason(offer, channel_ok=True))
        self.assertEqual(self.reason(offer, channel_ok=False), R.channel_required)
        self.assertEqual(self.reason(offer, channel_ok=None), R.channel_unknown)

    def test_channel_is_ignored_when_the_offer_has_none(self):
        offer = self.make_offer()
        for answer in (True, False, None):
            self.assertIsNone(self.reason(offer, channel_ok=answer))

    def test_check_customer_ignores_service_balance_and_channel(self):
        offer = self.make_offer(
            min_balance=10**9, channel="mychannel", min_order_amount=10**9
        )
        check_customer(self.db, offer, self.make_code(offer), self.user, NOW)


class TestPastPurchases(DiscountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()

    def stats(self):
        return purchase_stats(self.db, self.user.id)

    def test_free_test_order_does_not_count(self):
        self.make_order(self.user, total=0)
        self.assertEqual(self.stats(), (0, 0))

    def test_paid_and_completed_count_with_what_was_paid(self):
        self.make_order(self.user, OrderStatus.paid, total=300_000, discount=100_000)
        self.make_order(self.user, OrderStatus.completed, total=500_000)
        self.assertEqual(self.stats(), (2, 700_000))

    def test_an_order_of_zero_counts_when_it_used_a_code(self):
        order = self.make_order(self.user, total=500_000, discount=500_000)
        self.assertEqual(self.stats(), (0, 0))
        offer = self.make_offer()
        self.make_use(offer, self.make_code(offer), self.user, order, paid=0)
        self.assertEqual(self.stats(), (1, 0))

    def test_open_pending_and_canceled_do_not_count(self):
        for status in (OrderStatus.open, OrderStatus.pending, OrderStatus.canceled):
            self.make_order(self.user, status)
        self.assertEqual(self.stats(), (0, 0))

    def test_other_customers_are_not_counted(self):
        self.make_order(self.make_user())
        self.assertEqual(self.stats(), (0, 0))
