"""What is written down when an admin changes settings, bank accounts and orders."""

import json
import unittest

from fastapi import HTTPException

from src import app
from src.activity.settings import SETTING_KEYS
from src.admins.models import AdminAuditLog
from src.admins.schemas import Admin
from src.commerce import router
from src.commerce.models import Payment, PaymentAccount
from src.commerce.schemas import OrderModify
from src.config_setting.models import ConfigSetting
from src.database import Base, get_db
from src.users.models import User
from src.utils.jwt import create_admin_token
from tests.admin_db import ADMIN_TABLES, call, make_admin, make_session
from tests.test_order_handling import OPEN, PAID, OrderCase
from tests.topup_db import TOPUP_TABLES


class AuditCase:
    def use(self, db):
        self.db = db
        self.boss = make_admin(db, "boss")
        app.dependency_overrides[get_db] = lambda: self.db
        self.addCleanup(app.dependency_overrides.clear)

    def request(self, method, path, body=None, status=200):
        token = create_admin_token(self.boss.id, self.boss.session_version)
        answer = call(method, "/api" + path, body=body, token=token)
        self.assertEqual(answer.status, status, answer.text)
        self.db.rollback()  # what was not committed must not count
        return answer

    def log(self, action):
        rows = self.db.query(AdminAuditLog).filter_by(action=action).all()
        for row in rows:
            self.assertEqual(
                (row.actor_id, row.target_id, row.ip), (self.boss.id, None, "1.1.1.1")
            )
        return [row.details for row in rows]


class SettingsAuditTest(AuditCase, unittest.TestCase):
    def setUp(self):
        self.use(make_session(ConfigSetting.__table__))
        self.addCleanup(self.db.close)

    def test_only_key_names_are_kept(self):
        one = {"key": "TELEGRAM_API_TOKEN", "value": "1:secret"}
        self.request("POST", "/settings", one)
        self.request("PUT", "/settings/X", {**one, "value": "2:secret"})
        many = {"TELEGRAM_API_TOKEN": "2:secret", "A": "secret", "B": 5}
        self.request("POST", "/settings/bulk", {"settings": many})
        self.request("DELETE", "/settings/A")
        self.request("DELETE", "/settings/missing", status=404)
        log = self.log("settings_changed")
        self.assertEqual(
            log,
            [
                {"keys": ["TELEGRAM_API_TOKEN"]},
                {"keys": ["TELEGRAM_API_TOKEN"]},
                {"keys": ["A", "B"]},
                {"keys": ["A"]},
            ],
        )
        self.assertNotIn("secret", json.dumps(log))

    def test_saving_the_same_values_is_no_change(self):
        body = {"settings": {"A": "x"}}
        self.request("POST", "/settings/bulk", body)
        self.request("POST", "/settings/bulk", body)
        self.assertEqual(len(self.log("settings_changed")), 1)

    def test_invite_settings(self):
        settings = self.request("GET", "/referral/settings").json()
        settings["monthly_cap"] += 1
        self.request("PUT", "/referral/settings", settings)
        self.assertEqual(
            self.log("settings_changed"), [{"keys": ["REFERRAL_MONTHLY_CAP"]}]
        )

    def test_how_long_the_activity_log_is_kept(self):
        for _ in range(2):  # the second changes nothing
            self.request("PUT", "/activity/settings", {"event_days": 7})
        self.assertEqual(
            self.log("settings_changed"), [{"keys": [SETTING_KEYS["event_days"]]}]
        )


class PaymentAccountAuditTest(AuditCase, unittest.TestCase):
    CARD = {
        "card_number": "1" * 16,
        "account_number": "100",
        "owner_name": "Ali",
        "owner_family": "A",
    }

    def setUp(self):
        self.use(
            make_session(*[t for t in TOPUP_TABLES if t.name != "bonus_audit_log"])
        )
        self.addCleanup(self.db.close)
        self.db.add(PaymentAccount(id=5, user_id=1, enable=True, **self.CARD))
        self.db.commit()

    def test_edit(self):
        body = {**self.CARD, "card_number": "2" * 16, "user_id": 1}
        self.request("PUT", "/payment-accounts/5", body)
        (details,) = self.log("payment_account_edited")
        self.assertEqual(details["payment_account_id"], 5)
        self.assertEqual(details["card_number"], {"old": "1" * 16, "new": "2" * 16})
        self.assertNotIn("owner_name", details)

    def test_delete(self):
        self.request("DELETE", "/payment-accounts/5")
        self.assertEqual(
            self.log("payment_account_deleted"),
            [
                {
                    "payment_account_id": 5,
                    "card_number": {"old": "1" * 16, "new": None},
                    "account_number": {"old": "100", "new": None},
                }
            ],
        )

    def test_a_refused_delete_is_not_recorded(self):
        self.db.add(Payment(user_id=1, payment_account_id=5, total=1))
        self.db.commit()
        self.request("DELETE", "/payment-accounts/5", status=409)
        self.assertEqual(self.log("payment_account_deleted"), [])

    def test_create(self):
        self.db.add(User(id=1, username="ali"))
        self.db.commit()
        body = {**self.CARD, "card_number": "3" * 16, "account_number": "300"}
        body["user_id"] = 1
        self.request("POST", "/payment-accounts/", body)
        self.assertEqual(
            self.log("payment_account_created"),
            [
                {
                    "card_number": {"old": None, "new": "3" * 16},
                    "account_number": {"old": None, "new": "300"},
                }
            ],
        )


class OrderAuditTest(AuditCase, OrderCase):
    def setUp(self):
        super().setUp()
        Base.metadata.create_all(self.db.get_bind(), tables=ADMIN_TABLES)
        self.use(self.db)

    def edit(self, order, status=200, **fields):
        body = OrderModify(
            status=OPEN, user_id=1, **{"total_discount_amount": 0, **fields}
        )
        got = 200
        try:
            router.modify_order(
                order.id,
                body,
                db=self.db,
                admin=Admin.from_orm(self.boss),
                ip="1.1.1.1",
            )
        except HTTPException as error:
            got = error.status_code
        self.assertEqual(got, status)
        self.db.rollback()

    def test_edit(self):
        order = self.order(OPEN)
        old = order.total
        self.edit(order, total=old + 5, duration=order.duration)
        (details,) = self.log("order_edited")
        self.assertEqual(details["order_id"], order.id)
        self.assertEqual(details["total"], {"old": old, "new": old + 5})
        self.assertNotIn("duration", details)

    def test_the_price_of_a_plan_is_recorded_not_what_was_sent(self):
        order = self.order(OPEN)
        self.edit(order, total=1, service_id=2)
        (details,) = self.log("order_edited")
        self.assertEqual(details["total"]["new"], 150000)

    def test_a_refused_edit_is_not_recorded(self):
        self.pay(100000)
        self.edit(self.order(PAID), status=409, total=5)
        self.assertEqual(self.log("order_edited"), [])


if __name__ == "__main__":
    unittest.main()
