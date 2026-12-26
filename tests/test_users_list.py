# tests/test_users_list.py
"""Users list: quick-filter segments, drawer filters, search and per-user stats."""

import unittest
from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.activity.models import ActivityLog
import src.accounts.models as account_models
import src.commerce.models as commerce_models
import src.users.models as user_models
import src.users.service as service
from src.commerce.schemas import OrderStatus, PaymentStatus, TransactionType
from src.database import Base

User = user_models.User
Account = account_models.Account

TABLES = [
    User.__table__,
    Account.__table__,
    ActivityLog.__table__,
    commerce_models.Payment.__table__,
    commerce_models.Order.__table__,
    commerce_models.Transaction.__table__,
]


class UsersListTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine, tables=TABLES)
        self.db = sessionmaker(bind=engine)()
        now = datetime.utcnow()

        def user(uid, **kw):
            u = User(id=uid, username=f"user{uid}", first_name=f"U{uid}", **kw)
            self.db.add(u)
            return u

        def account(aid, uid, **kw):
            self.db.add(
                Account(
                    id=aid,
                    user_id=uid,
                    host_zone_id=1,
                    uuid=f"00000000-0000-4000-8000-{aid:012d}",
                    email=f"acc{aid}@x",
                    **kw,
                )
            )

        user(1, balance=50_000, created_at=now - timedelta(days=30))
        user(
            2, balance=-10_000, referral_user_id=1, created_at=now - timedelta(days=30)
        )
        user(3, balance=0, referral_user_id=1, created_at=now - timedelta(days=1))
        user(4, balance=0, enable=False, created_at=now - timedelta(days=30))

        # user 1: one active, one expired, one over quota
        account(1, 1, enable=True, data_limit=0, expired_at=now + timedelta(days=5))
        account(2, 1, enable=True, data_limit=0, expired_at=now - timedelta(days=1))
        account(3, 1, enable=True, data_limit=100, used_traffic=100)
        # user 2: disabled account only
        account(4, 2, enable=False, data_limit=0)

        self.db.add_all(
            [
                commerce_models.Payment(
                    user_id=1, total=200_000, status=PaymentStatus.paid
                ),
                commerce_models.Payment(
                    user_id=1, total=999, status=PaymentStatus.pending
                ),
                commerce_models.Order(
                    user_id=1,
                    host_zone_id=1,
                    total=120_000,
                    total_discount_amount=20_000,
                    status=OrderStatus.completed,
                ),
                commerce_models.Order(
                    user_id=1, host_zone_id=1, total=500, status=OrderStatus.canceled
                ),
                commerce_models.Transaction(
                    user_id=1, amount=30_000, type=TransactionType.bonus
                ),
                commerce_models.Transaction(
                    user_id=1, amount=200_000, type=TransactionType.payment
                ),
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def ids(self, **kw):
        users, total = service.get_users(
            self.db, sort=[service.UserSortingOptions["created"]], **kw
        )
        return sorted(u.id for u in users), total

    def test_segments(self):
        S = service.UserSegment
        self.assertEqual(self.ids(segment=S.active)[0], [1])
        self.assertEqual(self.ids(segment=S.debt)[0], [2])
        self.assertEqual(self.ids(segment=S.balance)[0], [1])
        self.assertEqual(self.ids(segment=S.referrers)[0], [1])
        self.assertEqual(self.ids(segment=S.no_accounts)[0], [3, 4])
        self.assertEqual(self.ids(segment=S.new)[0], [3])
        self.assertEqual(self.ids(segment=S.disabled)[0], [4])
        self.assertEqual(self.ids(segment=S.all)[0], [1, 2, 3, 4])

    def test_segment_counts_match_lists(self):
        counts = service.count_user_segments(self.db)
        for segment in service.UserSegment:
            self.assertEqual(
                counts[segment.value], self.ids(segment=segment)[1], segment
            )

    def test_search_does_not_duplicate_multi_account_users(self):
        ids, total = self.ids(q="U1")
        self.assertEqual(ids, [1])
        self.assertEqual(total, 1)

    def test_search_by_account_email(self):
        self.assertEqual(self.ids(q="acc4@x")[0], [2])

    def test_drawer_filters(self):
        self.assertEqual(self.ids(balance_min=0)[0], [1, 3, 4])
        self.assertEqual(self.ids(balance_max=-1)[0], [2])
        self.assertEqual(self.ids(referral_user_id=1)[0], [2, 3])
        self.assertEqual(self.ids(has_referrer=0)[0], [1, 4])
        self.assertEqual(self.ids(enable=0)[0], [4])

    def test_sort_by_invited_and_balance(self):
        users, _ = service.get_users(
            self.db, sort=[service.UserSortingOptions["-invited"]]
        )
        self.assertEqual(users[0].id, 1)
        users, _ = service.get_users(
            self.db, sort=[service.UserSortingOptions["balance"]]
        )
        self.assertEqual(users[0].id, 2)
        users, _ = service.get_users(
            self.db, sort=[service.UserSortingOptions["-spent"]]
        )
        self.assertEqual(users[0].id, 1)

    def test_stats(self):
        users, _ = service.get_users(
            self.db, sort=[service.UserSortingOptions["created"]]
        )
        service.attach_user_stats(self.db, users)
        u1 = next(u for u in users if u.id == 1)
        self.assertEqual((u1.active_accounts, u1.total_accounts), (1, 3))
        self.assertEqual(u1.invited_count, 2)
        self.assertEqual(u1.bonus_total, 30_000)
        self.assertEqual(u1.total_paid, 200_000)
        self.assertEqual(u1.total_spent, 100_000)  # net of discount, canceled excluded
        self.assertEqual(u1.orders_count, 1)
        u3 = next(u for u in users if u.id == 3)
        self.assertEqual(
            (u3.total_accounts, u3.invited_count, u3.total_spent), (0, 0, 0)
        )
        self.assertEqual(u3.referrer_name, "U1")
        self.assertIsNone(u1.referrer_name)


class UsersRouterTest(UsersListTest):
    """Router layer: route order, param handling, serialization of attached stats."""

    # Only run this class's own tests, not the inherited service tests again.
    def run(self, result=None):
        if self._testMethodName.startswith("test_router_"):
            return super().run(result)
        return result

    def test_router_segments_route_declared_before_user_id(self):
        import src.users.router as router

        paths = [r.path for r in router.router.routes]
        self.assertLess(paths.index("/users/segments"), paths.index("/users/{user_id}"))
        counts = router.get_user_segments(db=self.db, admin=None)
        self.assertEqual(counts["referrers"], 1)

    def test_router_list_with_stats_and_aware_dates(self):
        from datetime import timezone

        import src.users.router as router
        from src.users.schemas import UsersResponse

        body = router.get_users(
            offset=None,
            limit=10,
            sort="-invited",
            enable=-1,
            is_debt=False,
            q=None,
            segment=service.UserSegment.active,
            banned=-1,
            balance_min=None,
            balance_max=None,
            created_from=datetime(2000, 1, 1, tzinfo=timezone.utc),
            created_to=datetime.now(timezone.utc) + timedelta(days=1),
            referral_user_id=None,
            has_referrer=-1,
            with_stats=True,
            db=self.db,
            admin=None,
        )
        data = UsersResponse(**body).dict()
        self.assertEqual(data["total"], 1)
        u = data["users"][0]
        self.assertEqual((u["active_accounts"], u["total_accounts"]), (1, 3))
        self.assertEqual(
            (u["invited_count"], u["bonus_total"], u["total_spent"]),
            (2, 30_000, 100_000),
        )

    def test_router_lookup_is_lean_filtered_and_sorted(self):
        import src.users.router as router
        from src.users.schemas import UserLookupResponse

        def lookup(**kw):
            args = dict(q=None, sort="balance", segment=None, offset=0, limit=30)
            args.update(kw)
            body = router.lookup_users(db=self.db, admin=None, **args)
            return UserLookupResponse(**body).dict()["users"]

        rows = lookup()
        self.assertEqual(rows[0]["id"], 2)  # lowest balance first
        self.assertNotIn("accounts", rows[0])
        self.assertEqual(
            [u["id"] for u in lookup(segment=service.UserSegment.debt)], [2]
        )
        self.assertEqual(len(lookup(offset=3, limit=2)), 1)

        paths = [r.path for r in router.router.routes]
        self.assertLess(paths.index("/users/lookup"), paths.index("/users/{user_id}"))

    def test_router_edit_keeps_stats(self):
        import src.users.router as router
        from src.users.schemas import UserModify, UserResponse

        db_user = router.modify_user(
            user_id=1,
            user=UserModify(id=1, username="user1", first_name="Renamed"),
            db=self.db,
            admin=None,
        )
        data = UserResponse.from_orm(db_user).dict()
        self.assertEqual(data["invited_count"], 2)
        self.assertEqual(data["total_paid"], 200_000)


if __name__ == "__main__":
    unittest.main()
