import unittest

from fastapi import HTTPException
from jose import jwt

from src.admins.schemas import Admin
from src.config import JWT_SECRET_KEY
from src.utils.jwt import create_admin_token, create_subscription_token
from tests.admin_db import make_admin, make_session

# The key that used to be committed to the repository (issue #89).
LEAKED_KEY = "5c1aa9ebd8c25390fa309bcf3a187d4cd05d623484a88e60c30a48ede7770501"


class AdminTokenTest(unittest.TestCase):
    def setUp(self):
        self.db = make_session()
        self.boss = make_admin(self.db, "boss")

    def tearDown(self):
        self.db.close()

    def assertStatus(self, status, dependency, token, detail=None):
        with self.assertRaises(HTTPException) as ctx:
            dependency(db=self.db, token=token)
        self.assertEqual(ctx.exception.status_code, status)
        if detail:
            self.assertEqual(ctx.exception.detail, detail)

    def assertRejected(self, token):
        self.assertStatus(401, Admin.get_signed_in, token)

    def signed(self, key=JWT_SECRET_KEY, **claims):
        claims = {"sub": str(self.boss.id), "ver": 1, "access": "panel", **claims}
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, key, algorithm="HS256")

    def test_own_token_is_accepted(self):
        admin = Admin.get_current(db=self.db, token=create_admin_token(self.boss.id, 1))
        self.assertEqual((admin.id, admin.username), (self.boss.id, "boss"))
        self.assertEqual(Admin.get_current(db=self.db, token=self.signed()), admin)

    def test_token_signed_with_leaked_key_is_rejected(self):
        self.assertRejected(self.signed(key=LEAKED_KEY))

    def test_tokens_of_another_kind_are_rejected(self):
        self.assertRejected(self.signed(ver=None))
        self.assertRejected(self.signed(ver="1"))
        self.assertRejected(self.signed(ver=True))
        self.assertRejected(self.signed(sub="boss", access="sudo", ver=None))
        self.assertRejected(self.signed(access="subscription"))
        self.assertRejected(create_subscription_token(str(self.boss.id)))
        self.assertRejected("nonsense")

    def test_unknown_id_is_rejected(self):
        self.assertRejected(create_admin_token(999, 1))

    def test_disabling_ends_the_session(self):
        token = create_admin_token(self.boss.id, 1)
        self.boss.enable = False
        self.db.commit()
        self.assertRejected(token)

    def test_a_new_session_version_ends_the_session(self):
        token = create_admin_token(self.boss.id, 1)
        self.boss.session_version = 2
        self.db.commit()
        self.assertRejected(token)

    def test_role_comes_from_the_database(self):
        row = make_admin(self.db, "sara", role="owner")
        token = create_admin_token(row.id, 1)
        self.assertEqual(Admin.get_owner(db=self.db, token=token).username, "sara")
        row.role = "admin"
        self.db.commit()
        self.assertStatus(403, Admin.get_owner, token)

    def test_temporary_password_opens_only_the_password_change(self):
        row = make_admin(self.db, "sara", must_change_password=True)
        token = create_admin_token(row.id, 1)
        self.assertTrue(
            Admin.get_signed_in(db=self.db, token=token).must_change_password
        )
        for dependency in (Admin.get_current, Admin.get_owner):
            self.assertStatus(403, dependency, token, "password_change_required")


if __name__ == "__main__":
    unittest.main()
