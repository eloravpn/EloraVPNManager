"""Profile and admin management, through the real routes."""

import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from src import app
from src.admins import service
from src.admins.models import AdminAccount, AdminAuditLog, AdminLinkCode
from src.admins.throttle import Throttle
from src.database import get_db
from src.utils.jwt import create_admin_token
from tests.admin_db import PASSWORD, call, make_admin, make_session

NEW = "another good password"


class AdminApiTest(unittest.TestCase):
    def setUp(self):
        self.db = make_session()
        patcher = patch.object(service, "throttle", Throttle())
        patcher.start()
        self.addCleanup(patcher.stop)
        app.dependency_overrides[get_db] = lambda: self.db
        self.addCleanup(app.dependency_overrides.clear)
        self.addCleanup(self.db.close)
        self.texts = []
        self.boss = make_admin(self.db, "boss")
        self.reza = make_admin(self.db, "reza", role="admin")

    def call(self, method, path, body=None, by=None, token=None):
        by = by or self.boss
        token = token or create_admin_token(by.id, by.session_version)
        answer = call(method, "/api" + path, body=body, token=token)
        self.texts.append(answer.text)
        self.db.expire_all()
        return answer

    def ok(self, *args, **kwargs):
        answer = self.call(*args, **kwargs)
        self.assertEqual(answer.status, 200, answer.text)
        return answer.json()

    def refused(self, status, *args, **kwargs):
        answer = self.call(*args, **kwargs)
        self.assertEqual(answer.status, status, answer.text)
        return answer

    def tearDown(self):
        for text in self.texts:
            self.assertNotIn("$2b$", text)
            self.assertNotIn("hashed", text)
        log = json.dumps([r.details for r in self.db.query(AdminAuditLog)])
        for secret in (PASSWORD, NEW, "$2b$"):
            self.assertNotIn(secret, log)

    def log(self, action):
        return self.db.query(AdminAuditLog).filter_by(action=action).all()

    def add_code(self, admin):
        code = AdminLinkCode(
            admin_id=admin.id,
            code_hash=f"{admin.id}" * 64,
            expires_at=datetime.utcnow() + timedelta(minutes=10),
        )
        self.db.add(code)
        self.db.commit()
        return code

    # --- one's own profile

    def test_me(self):
        me = self.ok("GET", "/admin/me", by=self.reza)
        self.assertEqual((me["username"], me["role"]), ("reza", "admin"))
        self.assertEqual(
            (me["time_zone"], me["date_format"]), ("Asia/Tehran", "jalali")
        )
        self.assertNotIn("session_version", me)

    def test_change_own_profile(self):
        body = {
            "full_name": " Reza M. ",
            "email_address": "reza@example.com",
            "time_zone": "Europe/Berlin",
            "date_format": "gregorian",
            "language": "en",
            "start_page": "orders",
            "rows_per_page": 20,
            "alert_messages": False,
        }
        me = self.ok("PUT", "/admin/me", body, by=self.reza)
        self.assertEqual({k: me[k] for k in body}, {**body, "full_name": "Reza M."})
        self.assertTrue(me["alert_receipts"])
        (row,) = self.log("admin_edited")
        self.assertEqual((row.actor_id, row.target_id), (self.reza.id, self.reza.id))
        self.assertEqual(row.details["full_name"], {"old": None, "new": "Reza M."})
        self.assertNotIn("phone_number", row.details)

    def test_a_profile_cannot_carry_more(self):
        for extra in ("role", "enable", "username", "telegram_id", "session_version"):
            self.refused(422, "PUT", "/admin/me", {extra: "owner"}, by=self.reza)
        self.assertEqual(self.reza.role, "admin")

    def test_profile_values_are_checked(self):
        for body in (
            {"time_zone": "Mars/Base"},
            {"time_zone": None},
            {"rows_per_page": 25},
            {"start_page": "nowhere"},
            {"language": "de"},
            {"date_format": "lunar"},
            {"email_address": "no-at-sign"},
            {"email_address": "a@" + "x" * 254},
            {"full_name": "x" * 129},
            {"full_name": "a\0b"},
            {"alert_system": None},
        ):
            self.refused(422, "PUT", "/admin/me", body, by=self.reza)

    def test_emails(self):
        self.ok("PUT", "/admin/me", {"email_address": "Me@example.com"}, by=self.reza)
        answer = self.refused(
            409, "PUT", "/admin/me", {"email_address": "me@EXAMPLE.com"}
        )
        self.assertIn("email", answer.json()["detail"])
        for admin in (self.reza, self.boss):
            me = self.ok("PUT", "/admin/me", {"email_address": ""}, by=admin)
            self.assertIsNone(me["email_address"])

    def test_change_own_password(self):
        self.reza.must_change_password = True
        code = self.add_code(self.reza)
        old = create_admin_token(self.reza.id, 1)
        path = "/admin/me/password"
        body = {"current_password": "wrong", "new_password": NEW}
        self.refused(400, "POST", path, body, by=self.reza)
        for bad in (PASSWORD, "short", "x" * 73):
            body = {"current_password": PASSWORD, "new_password": bad}
            self.refused(400, "POST", path, body, by=self.reza)
        body = {"current_password": PASSWORD, "new_password": NEW}
        token = self.ok("POST", path, body, by=self.reza)["access_token"]
        self.refused(401, "GET", "/admin/me", token=old)
        self.assertFalse(
            self.ok("GET", "/admin/me", token=token)["must_change_password"]
        )
        self.assertIsNotNone(code.used_at)
        self.assertEqual(len(self.log("password_changed")), 1)

    def test_sign_out_everywhere(self):
        token = create_admin_token(self.reza.id, 1)
        self.ok("POST", "/admin/me/sign-out-everywhere", token=token)
        self.refused(401, "GET", "/admin/me", token=token)
        self.assertEqual(len(self.log("signed_out_everywhere")), 1)

    # --- managing admins

    def create(self, username="sara", **fields):
        body = {
            "username": username,
            "role": "admin",
            "current_password": PASSWORD,
            **fields,
        }
        return self.call("POST", "/admins/", body)

    def test_create(self):
        answer = self.create(full_name="Sara K.")
        self.assertEqual(answer.status, 200, answer.text)
        created = answer.json()
        self.assertTrue(created["admin"]["must_change_password"])
        form = {"username": "sara", "password": created["temporary_password"]}
        self.assertEqual(call("POST", "/api/admin/token", form=form).status, 200)
        (row,) = self.log("admin_created")
        self.assertNotIn(created["temporary_password"], json.dumps(row.details))
        self.assertEqual(row.target_id, created["admin"]["id"])

    def test_create_refuses(self):
        self.assertEqual(self.create("REZA").status, 409)
        for bad in ("ab", "has space", "سارا", "x" * 65, "a\0bc", "sara\n"):
            self.assertEqual(self.create(bad).status, 422, repr(bad))
        self.assertEqual(self.create(role="root").status, 422)
        self.assertEqual(self.create(enable=False).status, 422)
        self.assertEqual(self.create(current_password="wrong").status, 400)
        self.assertEqual(self.db.query(AdminAccount).count(), 2)

    def test_edit(self):
        path = f"/admins/{self.reza.id}"
        self.ok("PUT", path, {"full_name": "Reza"})
        self.ok("PUT", path, {"phone_number": "0912"})
        got = self.ok("GET", path)
        self.assertEqual((got["full_name"], got["phone_number"]), ("Reza", "0912"))
        self.refused(422, "PUT", path, {"username": "other"})
        self.refused(422, "PUT", path, {"telegram_id": 5})
        self.refused(422, "PUT", path, {"enable": None})
        self.refused(404, "GET", "/admins/999")
        self.refused(404, "PUT", "/admins/999", {"full_name": "x"})

    def test_changing_a_role_needs_the_password(self):
        path = f"/admins/{self.reza.id}"
        self.refused(400, "PUT", path, {"role": "owner"})
        self.refused(400, "PUT", path, {"role": "owner", "current_password": "wrong"})
        self.assertEqual(self.reza.role, "admin")
        self.ok("PUT", path, {"role": "admin"})  # the same role is no change
        got = self.ok("PUT", path, {"role": "owner", "current_password": PASSWORD})
        self.assertEqual(got["role"], "owner")
        (row,) = self.log("role_changed")
        self.assertEqual(row.details, {"old": "admin", "new": "owner"})

    def test_disable_and_enable(self):
        path = f"/admins/{self.reza.id}"
        token = create_admin_token(self.reza.id, 1)
        code = self.add_code(self.reza)
        self.ok("PUT", path, {"enable": False})
        self.refused(401, "GET", "/admin/me", token=token)
        self.assertIsNotNone(code.used_at)
        self.ok("PUT", path, {"enable": True})
        self.refused(401, "GET", "/admin/me", token=token)
        self.assertEqual(
            (len(self.log("admin_disabled")), len(self.log("admin_enabled"))), (1, 1)
        )

    def test_reset_password(self):
        path = f"/admins/{self.reza.id}/reset-password"
        token = create_admin_token(self.reza.id, 1)
        code = self.add_code(self.reza)
        self.refused(400, "POST", path, {"current_password": "wrong"})
        got = self.ok("POST", path, {"current_password": PASSWORD})
        self.assertTrue(got["admin"]["must_change_password"])
        self.refused(401, "GET", "/admin/me", token=token)
        form = {"username": "reza", "password": got["temporary_password"]}
        self.assertEqual(call("POST", "/api/admin/token", form=form).status, 200)
        form["password"] = PASSWORD
        self.assertEqual(call("POST", "/api/admin/token", form=form).status, 401)
        self.assertIsNotNone(code.used_at)
        self.assertEqual(len(self.log("password_reset")), 1)

    def test_not_on_oneself(self):
        make_admin(self.db, "second")
        path = f"/admins/{self.boss.id}"
        password = {"current_password": PASSWORD}
        self.refused(409, "PUT", path, {"role": "admin", **password})
        self.refused(409, "PUT", path, {"enable": False})
        self.refused(409, "POST", path + "/reset-password", password)
        self.ok("PUT", path, {"full_name": "The Boss"})

    def test_the_last_enabled_owner_stays(self):
        other = make_admin(self.db, "second")
        make_admin(self.db, "off", enable=False)
        change = service.change_admin
        for fields in ({"role": "admin"}, {"enable": False}):
            # boss is gone in the meantime: nobody but `second` is left
            self.boss.enable = False
            self.db.commit()
            with self.assertRaises(Exception) as ctx:
                change(self.db, other.id, fields, actor_id=self.boss.id, ip="1.1.1.1")
            self.assertEqual(ctx.exception.status_code, 409)
            self.assertEqual(
                ctx.exception.detail, "At least one enabled owner is needed"
            )
            self.db.rollback()
        self.boss.enable = True
        self.db.commit()
        body = {"role": "admin", "current_password": PASSWORD}
        self.ok("PUT", f"/admins/{other.id}", body)

    def test_list_and_activity(self):
        self.ok("PUT", f"/admins/{self.reza.id}", {"full_name": "Reza"})
        self.ok("PUT", "/admin/me", {"full_name": "Boss"})
        got = self.ok("GET", "/admins/")
        self.assertEqual(
            (got["total"], [a["username"] for a in got["admins"]]),
            (2, ["boss", "reza"]),
        )
        got = self.ok("GET", "/admins/activity?limit=1")
        self.assertEqual((got["total"], got["activity"][0]["target"]), (2, "boss"))
        got = self.ok("GET", f"/admins/activity?admin_id={self.reza.id}")
        self.assertEqual(
            [(r["actor"], r["target"], r["action"]) for r in got["activity"]],
            [("boss", "reza", "admin_edited")],
        )
        self.refused(422, "GET", "/admins/activity?limit=101")

    def test_admins_may_not_manage(self):
        i = self.boss.id
        for method, path in (
            ("GET", "/admins/"),
            ("GET", "/admins/activity"),
            ("GET", f"/admins/{i}"),
            ("POST", "/admins/"),
            ("PUT", f"/admins/{i}"),
            ("POST", f"/admins/{i}/reset-password"),
        ):
            self.refused(403, method, path, {}, by=self.reza)


if __name__ == "__main__":
    unittest.main()
