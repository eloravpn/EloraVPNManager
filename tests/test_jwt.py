import unittest
from unittest.mock import patch

from fastapi import HTTPException
from jose import jwt

from src.admins.schemas import Admin
from src.config import SUDOERS
from src.utils.jwt import create_admin_token

# The key that used to be committed to the repository (issue #89).
LEAKED_KEY = "5c1aa9ebd8c25390fa309bcf3a187d4cd05d623484a88e60c30a48ede7770501"


class AdminTokenTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(SUDOERS, {"boss": "s3cret-pass"}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assertRejected(self, token):
        with self.assertRaises(HTTPException) as ctx:
            Admin.get_current(db=None, token=token)
        self.assertEqual(ctx.exception.status_code, 401)

    def test_own_sudo_token_is_accepted(self):
        token = create_admin_token("boss", is_sudo=True)
        self.assertEqual(Admin.get_current(db=None, token=token).username, "boss")

    def test_token_signed_with_leaked_key_is_rejected(self):
        claims = {"sub": "boss", "access": "sudo"}
        self.assertRejected(jwt.encode(claims, LEAKED_KEY, algorithm="HS256"))

    def test_signed_token_for_non_sudoer_is_rejected(self):
        self.assertRejected(create_admin_token("nobody", is_sudo=True))
        self.assertRejected(create_admin_token("boss"))


if __name__ == "__main__":
    unittest.main()
