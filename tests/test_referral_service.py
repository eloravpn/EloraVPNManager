import unittest

from sqlalchemy.orm import sessionmaker

from tests.referral_db import make_engine
from src.referral.models import Referral
from src.referral.schemas import ReferralStatus
from src.referral.service import register_referral
from src.users.models import User


class TestRegisterReferral(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.db.add_all(
            [
                User(id=1, username="inviter", hashed_password="x", enable=True),
                User(id=2, username="friend", hashed_password="x", enable=True),
                User(id=3, username="other", hashed_password="x", enable=True),
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_register_creates_pending_row(self):
        row = register_referral(self.db, inviter_id=1, friend_id=2)

        self.assertIsNotNone(row)
        stored = self.db.query(Referral).one()
        self.assertEqual(stored.inviter_id, 1)
        self.assertEqual(stored.friend_id, 2)
        self.assertEqual(stored.status, ReferralStatus.pending.value)
        self.assertIsNone(stored.rewarded_at)

    def test_register_refuses_self_invite(self):
        self.assertIsNone(register_referral(self.db, inviter_id=1, friend_id=1))
        self.assertEqual(self.db.query(Referral).count(), 0)

    def test_register_is_idempotent_per_friend(self):
        register_referral(self.db, inviter_id=1, friend_id=2)

        self.assertIsNone(register_referral(self.db, inviter_id=3, friend_id=2))
        rows = self.db.query(Referral).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].inviter_id, 1)


if __name__ == "__main__":
    unittest.main()
