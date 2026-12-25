"""Signing in through the real route."""

import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi import HTTPException

from src import app
from src.admins import service
from src.admins.models import AdminAccount, AdminAuditLog
from src.admins.throttle import Throttle
from src.database import get_db
from tests.admin_db import PASSWORD, call, make_admin, make_session

WRONG = "wrong password"


class SignInTest(unittest.TestCase):
    def setUp(self):
        self.db = make_session()
        self.now = 1000.0
        patcher = patch.object(service, "throttle", Throttle(clock=lambda: self.now))
        patcher.start()
        self.addCleanup(patcher.stop)
        app.dependency_overrides[get_db] = lambda: self.db
        self.addCleanup(app.dependency_overrides.clear)
        self.addCleanup(self.db.close)
        self.sara = make_admin(self.db, "sara")

    def sign_in(self, username, password, address="1.1.1.1"):
        form = {"username": username, "password": password}
        return call("POST", "/api/admin/token", form=form, address=address)

    def attack(self, username="sara"):
        for i in range(60):
            self.sign_in(username, WRONG, address=f"10.0.0.{i}")

    def actions(self):
        return [row.action for row in self.db.query(AdminAuditLog)]

    def test_right_password(self):
        answer = self.sign_in("SARA", PASSWORD)
        self.assertEqual(answer.status, 200)
        self.assertEqual(answer.json()["token_type"], "bearer")
        self.db.refresh(self.sara)
        self.assertIsNotNone(self.sara.last_login_at)
        row = self.db.query(AdminAuditLog).one()
        self.assertEqual(
            (row.action, row.actor_id, row.ip), ("sign_in", self.sara.id, "1.1.1.1")
        )

    def test_same_answer_for_unknown_wrong_and_disabled(self):
        make_admin(self.db, "off", enable=False)
        tries = [("sara", WRONG), ("nobody", WRONG), ("off", WRONG), ("off", PASSWORD)]
        answers = [self.sign_in(*t) for t in tries]
        self.assertEqual(
            {(a.status, a.text) for a in answers}, {(401, answers[0].text)}
        )
        self.assertEqual(answers[0].headers["www-authenticate"], "Bearer")

    def test_names_the_database_cannot_take_are_just_unknown(self):
        # PostgreSQL refuses NUL in a text; SQLite does not, so look at the queries
        with (
            patch.object(self.db, "query") as query,
            patch.object(self.db, "execute") as execute,
        ):
            for name in ("a\0b", "x" * 129):
                self.assertEqual(self.sign_in(name, WRONG).status, 401)
        query.assert_not_called()
        execute.assert_not_called()

    def test_odd_passwords_are_just_wrong(self):
        for password in ("رمز" * 40, "a\0b"):
            self.assertEqual(self.sign_in("sara", password).status, 401)

    def test_throttled_answer_has_retry_after(self):
        for name in ("nobody", "sara"):
            for _ in range(5):
                self.sign_in(name, WRONG)
            answer = self.sign_in(name, WRONG)
            self.assertEqual(
                (answer.status, answer.headers["retry-after"]), (429, "30")
            )
            self.assertIn("30 seconds", answer.json()["detail"])

    def test_the_moment_of_throttling_is_recorded_once_without_the_typed_name(self):
        for _ in range(8):
            self.sign_in("MyRealPassword", WRONG)
        rows = self.db.query(AdminAuditLog).all()
        self.assertEqual(
            [(r.action, r.actor_id) for r in rows], [("sign_in_throttled", None)]
        )
        self.assertNotIn("myrealpassword", json.dumps(rows[0].details).lower())

    def test_attacked_owner_can_sign_in_from_a_known_address(self):
        self.assertEqual(self.sign_in("sara", PASSWORD, "5.5.5.5").status, 200)
        self.attack()
        self.assertEqual(self.sign_in("sara", PASSWORD, "5.5.5.5").status, 200)
        self.assertEqual(self.sign_in("sara", PASSWORD, "6.6.6.6").status, 429)

    def test_an_address_is_known_for_30_days(self):
        self.sign_in("sara", PASSWORD, "5.5.5.5")
        self.db.query(AdminAuditLog).update(
            {"created_at": datetime.utcnow() - timedelta(days=31)}
        )
        self.db.commit()
        self.attack()
        self.assertEqual(self.sign_in("sara", PASSWORD, "5.5.5.5").status, 429)

    def test_a_known_address_does_not_help_another_admin(self):
        make_admin(self.db, "reza")
        self.sign_in("reza", PASSWORD, "5.5.5.5")
        self.attack("sara")
        self.assertEqual(self.sign_in("sara", PASSWORD, "5.5.5.5").status, 429)

    def test_temporary_password_works_during_an_attack(self):
        self.sara.must_change_password = True
        self.db.commit()
        self.attack()
        self.assertEqual(self.sign_in("sara", PASSWORD, "6.6.6.6").status, 200)

    def test_confirm_password(self):
        row = service.confirm_password(self.db, self.sara.id, PASSWORD, "1.1.1.1")
        self.assertEqual(row.id, self.sara.id)
        self.attack()  # the limit over all addresses does not apply here
        statuses = []
        for _ in range(6):
            with self.assertRaises(HTTPException) as ctx:
                service.confirm_password(self.db, self.sara.id, WRONG, "1.1.1.1")
            statuses.append(ctx.exception.status_code)
        self.assertEqual(statuses, [400] * 5 + [429])

    def test_confirming_has_a_limit_over_all_addresses(self):
        # without a proxy in front, a caller can invent a new address for every try
        def confirm(password, address):
            try:
                service.confirm_password(self.db, self.sara.id, password, address)
            except HTTPException as error:
                return error.status_code
            return 200

        statuses = [confirm(WRONG, f"10.0.0.{i}") for i in range(51)]
        self.assertEqual(statuses, [400] * 50 + [429])
        self.assertEqual(confirm(PASSWORD, "6.6.6.6"), 429)
        self.assertEqual(self.sign_in("sara", PASSWORD).status, 200)
        self.now += 901
        self.assertEqual(confirm(PASSWORD, "6.6.6.6"), 200)

    def reset_right_after_the_commit(self):
        """Another request ends all sessions before this one makes its token."""
        commit = self.db.commit

        def commit_then_reset():
            commit()
            self.db.query(AdminAccount).update(
                {"session_version": AdminAccount.session_version + 1}
            )
            commit()

        return patch.object(self.db, "commit", commit_then_reset)

    def test_a_reset_during_sign_in_ends_that_session_too(self):
        with self.reset_right_after_the_commit():
            token = self.sign_in("sara", PASSWORD).json()["access_token"]
        self.assertEqual(call("GET", "/api/admin/me", token=token).status, 401)

    def test_a_reset_during_a_password_change_ends_that_session_too(self):
        with self.reset_right_after_the_commit():
            token = service.change_password(
                self.db, self.sara.id, PASSWORD, "another good password", ip="1.1.1.1"
            )
        self.assertEqual(call("GET", "/api/admin/me", token=token).status, 401)


if __name__ == "__main__":
    unittest.main()
