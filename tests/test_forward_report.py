"""Admin forwards a customer's message: the report sent back."""

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.activity.models import ActivityLog
import src.accounts.models as account_models
import src.commerce.models as commerce_models
import src.users.models as user_models
from src.commerce.schemas import OrderStatus, PaymentStatus
from src.database import Base
from src.users.report import forward_report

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
GB = 1024**3


class ForwardReportTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine, tables=TABLES)
        self.db = sessionmaker(bind=engine)()
        self.now = datetime.utcnow()

    def tearDown(self):
        self.db.close()

    def user(self, uid, **kw):
        kw.setdefault("first_name", f"U{uid}")
        self.db.add(
            User(id=uid, username=f"user{uid}", telegram_chat_id=1000 + uid, **kw)
        )

    def account(self, aid, uid, **kw):
        kw.setdefault("enable", True)
        self.db.add(
            Account(
                id=aid,
                user_id=uid,
                host_zone_id=1,
                email=f"acc{aid}",
                uuid=f"00000000-0000-4000-8000-{aid:012d}",
                **kw,
            )
        )

    def report(self, chat_id=1001, sender_name=None):
        self.db.commit()
        sender = SimpleNamespace(id=chat_id, full_name="Tg Name", username="tg")
        return forward_report(self.db, sender, sender_name)

    def test_full_report(self):
        self.user(9, first_name="Sara", last_name="M")
        self.user(1, referral_user_id=9, balance=-50_000, telegram_username="ali")
        self.user(2, referral_user_id=1)
        self.account(
            1,
            1,
            data_limit=10 * GB,
            used_traffic=5 * GB,
            expired_at=datetime(2999, 1, 2),
        )
        self.account(2, 1, enable=False, data_limit=0)
        self.db.add_all(
            [
                commerce_models.Order(
                    user_id=1,
                    host_zone_id=1,
                    total=200_000,
                    duration=30,
                    data_limit=50 * GB,
                    status=OrderStatus.completed,
                    created_at=self.now - timedelta(days=2),
                ),
                # newer but never paid: not a purchase
                commerce_models.Order(
                    user_id=1,
                    host_zone_id=1,
                    total=777,
                    duration=7,
                    status=OrderStatus.open,
                    created_at=self.now,
                ),
                # newer free trial: not a purchase either
                commerce_models.Order(
                    user_id=1,
                    host_zone_id=1,
                    total=0,
                    duration=3,
                    status=OrderStatus.completed,
                    created_at=self.now,
                ),
                commerce_models.Payment(
                    user_id=1, total=150_000, status=PaymentStatus.paid
                ),
            ]
        )
        text = self.report()
        for part in [
            "U1",
            "@ali",
            "1001",
            "Balance: -50,000",
            "Invited by: Sara M",
            "Friends invited: 1",
            "paid 150,000",
            "200,000",
            "50.0 GiB",
            "30 days",
            "Active accounts: 1 of 2",
            "acc1",
            "50% of 10.0 GiB",
            "2999-01-02",
        ]:
            self.assertIn(part, text)
        self.assertNotIn("3 days", text)
        self.assertNotIn("7 days", text)
        self.assertNotIn("acc2", text)

    def test_empty_customer(self):
        self.user(1, first_name=None)
        self.account(1, 1, data_limit=None)
        text = self.report()
        self.assertIn("Invited by: -", text)
        self.assertIn("Last purchase: none", text)
        self.assertIn("unlimited", text)
        self.assertIn("never expires", text)

    def test_customer_text_is_escaped(self):
        self.user(1, first_name="<b>&x", telegram_username="a<b")
        text = self.report()
        self.assertIn("&lt;b&gt;&amp;x", text)
        self.assertNotIn("<b>&x", text)
        self.assertNotIn("a<b", text)

    def test_account_list_is_capped(self):
        self.user(1)
        for aid in range(1, 14):
            self.account(aid, 1, data_limit=0)
        text = self.report()
        self.assertIn("Active accounts: 13 of 13", text)
        self.assertEqual(text.count("✅"), 10)
        self.assertIn("and 3 more", text)

    def test_not_a_customer(self):
        text = self.report(chat_id=5)
        self.assertIn("Not a customer", text)
        self.assertIn("<code>5</code>", text)

    def test_hidden_sender_is_not_matched_by_name(self):
        self.user(1, first_name="Ali")
        self.db.commit()
        text = forward_report(self.db, None, "Ali <x>")
        self.assertIn("hides their identity", text)
        self.assertIn("Ali &lt;x&gt;", text)
        self.assertNotIn("1001", text)

    def test_forward_from_a_channel(self):
        self.assertIn("not from a person", forward_report(self.db, None, None))


if __name__ == "__main__":
    unittest.main()
