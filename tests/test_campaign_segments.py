import unittest
import uuid
from datetime import datetime, timedelta

from sqlalchemy.orm import sessionmaker

from src.accounts.models import Account
from src.campaign.schemas import CampaignSegment
from src.campaign.segments import count_recipients, recipients_query
from src.commerce.models import Order
from src.commerce.schemas import OrderStatus
from src.discount.models import DiscountCode, DiscountOffer, DiscountUse
from src.discount.schemas import DiscountType, OfferKind
from src.users.models import User
from tests.campaign_db import make_engine

NOW = datetime(2026, 12, 10, 12, 0, 0)


class TestCampaignSegments(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self._seq = 0
        self.u = {}
        self._build()
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _user(self, key, chat=True, banned=False, balance=0):
        user = User(
            username="user" + key,
            telegram_chat_id=(1000 + len(self.u)) if chat else None,
            balance=balance,
            enable=True,
            banned=banned,
        )
        self.db.add(user)
        self.db.flush()
        self.u[key] = user
        return user

    def _account(self, user, expired_at=None, used=0, data_limit=None):
        self._seq += 1
        acc = Account(
            user_id=user.id,
            host_zone_id=1,
            enable=True,
            expired_at=expired_at,
            used_traffic=used,
            data_limit=data_limit,
            uuid=str(uuid.uuid4()),
            email=f"acc{self._seq}@test",
        )
        self.db.add(acc)
        self.db.flush()
        return acc

    def _order(self, user, status, created_at, total=0, discount=0):
        order = Order(
            user_id=user.id,
            host_zone_id=1,
            status=status,
            created_at=created_at,
            total=total,
            total_discount_amount=discount,
        )
        self.db.add(order)
        self.db.flush()
        return order

    def _build(self):
        day = timedelta(days=1)
        # u1: active, expires in 3 days
        self._account(self._user("u1"), expired_at=NOW + 3 * day)
        # u2: expired 5 days ago, nothing else
        self._account(self._user("u2"), expired_at=NOW - 5 * day)
        # u3: expired 5 days ago AND an active account
        u3 = self._user("u3")
        self._account(u3, expired_at=NOW - 5 * day)
        self._account(u3, expired_at=NOW + 10 * day)
        # u4: balance, no accounts
        self._user("u4", balance=500)
        # u5: banned, with an active account
        self._account(self._user("u5", banned=True), expired_at=NOW + 10 * day)
        # u6: no telegram chat
        self._account(self._user("u6", chat=False), expired_at=NOW + 10 * day)
        # u7: completed purchase 40 days ago
        self._order(
            self._user("u7"), OrderStatus.completed, NOW - 40 * day, total=300_000
        )
        # u8: open order only
        self._order(self._user("u8"), OrderStatus.open, NOW - 1 * day)
        # u10: only the free test, stored as a completed order costing 0
        self._order(self._user("u10"), OrderStatus.completed, NOW - 40 * day)
        # u11: 40 days ago a 100% code made the order cost 0, but it was a purchase
        u11 = self._user("u11")
        order = self._order(
            u11, OrderStatus.completed, NOW - 40 * day, total=500_000, discount=500_000
        )
        offer = DiscountOffer(
            name="o",
            kind=OfferKind.shared,
            discount_type=DiscountType.percent,
            discount_value=100,
        )
        self.db.add(offer)
        self.db.flush()
        code = DiscountCode(offer_id=offer.id, code="FREE1234")
        self.db.add(code)
        self.db.flush()
        self.db.add(
            DiscountUse(
                offer_id=offer.id,
                code_id=code.id,
                user_id=u11.id,
                order_id=order.id,
                gross=500_000,
                service_discount=0,
                code_discount=500_000,
                paid=0,
                first_purchase=True,
            )
        )
        # u9: account at quota, not expired
        self._account(
            self._user("u9"),
            expired_at=NOW + 10 * day,
            used=1000,
            data_limit=1000,
        )

    def _ids(self, segment, days=None):
        return {u.id for u in recipients_query(self.db, segment, days, now=NOW).all()}

    def _id(self, key):
        return self.u[key].id

    def test_all_skips_banned_and_chatless(self):
        expected = {
            self._id(k)
            for k in ["u1", "u2", "u3", "u4", "u7", "u8", "u9", "u10", "u11"]
        }
        self.assertEqual(self._ids(CampaignSegment.all), expected)

    def test_active(self):
        self.assertEqual(
            self._ids(CampaignSegment.active),
            {self._id("u1"), self._id("u3")},
        )

    def test_has_balance(self):
        self.assertEqual(self._ids(CampaignSegment.has_balance), {self._id("u4")})

    def test_expired_recently_30(self):
        self.assertEqual(
            self._ids(CampaignSegment.expired_recently, 30), {self._id("u2")}
        )

    def test_expiring_soon_7(self):
        self.assertEqual(self._ids(CampaignSegment.expiring_soon, 7), {self._id("u1")})

    def test_never_bought(self):
        # u10 only took the free test, so is still a first-purchase target;
        # u11 paid nothing but used a code, so is not
        expected = {self._id(k) for k in ["u1", "u2", "u3", "u4", "u8", "u9", "u10"]}
        self.assertEqual(self._ids(CampaignSegment.never_bought), expected)

    def test_lapsed_buyers_30(self):
        self.assertEqual(
            self._ids(CampaignSegment.lapsed_buyers, 30),
            {self._id("u7"), self._id("u11")},
        )

    def test_lapsed_buyers_60_is_empty(self):
        self.assertEqual(self._ids(CampaignSegment.lapsed_buyers, 60), set())

    def test_count_matches_query(self):
        cases = [
            (CampaignSegment.all, None),
            (CampaignSegment.active, None),
            (CampaignSegment.has_balance, None),
            (CampaignSegment.expired_recently, 30),
            (CampaignSegment.expiring_soon, 7),
            (CampaignSegment.never_bought, None),
            (CampaignSegment.lapsed_buyers, 30),
        ]
        for segment, days in cases:
            with self.subTest(segment=segment):
                self.assertEqual(
                    count_recipients(self.db, segment, days),
                    recipients_query(self.db, segment, days).count(),
                )


if __name__ == "__main__":
    unittest.main()
