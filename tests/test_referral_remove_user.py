import unittest

from sqlalchemy.orm import sessionmaker

from src.commerce.models import Payment, PaymentAccount
from src.referral.models import Referral
from src.referral.service import register_referral
from src.users import service as user_service
from src.users.models import User
from tests.referral_db import make_engine


class TestRemoveUserWithReferrals(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine(
            extra_tables=[Payment.__table__, PaymentAccount.__table__]
        )
        self.db = sessionmaker(bind=self.engine)()
        self.db.add_all(
            [
                User(id=i, username=f"user{i}", hashed_password="x", enable=True)
                for i in (1, 2, 3, 4)
            ]
        )
        self.db.commit()
        register_referral(self.db, inviter_id=1, friend_id=2)
        register_referral(self.db, inviter_id=2, friend_id=3)
        register_referral(self.db, inviter_id=1, friend_id=4)
        # PostgreSQL enforces foreign keys; SQLite only when asked
        with self.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_removes_the_rows_on_both_sides(self):
        user_service.remove_user(self.db, user_service.get_user(self.db, 2))

        self.assertEqual(
            [(r.inviter_id, r.friend_id) for r in self.db.query(Referral)], [(1, 4)]
        )


if __name__ == "__main__":
    unittest.main()
