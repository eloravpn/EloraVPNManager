import hmac
import unittest
from hashlib import sha256
from unittest.mock import patch
from urllib.parse import urlencode

from src.admins.router import authenticate_sudo
from src.config import SUDOERS, build_sudoers
from src.utils.tg_webapp import validate_init_data


def signed_init_data(token):
    fields = {"query_id": "q1"}
    secret = hmac.new(b"WebAppData", token.encode(), sha256).digest()
    fields["hash"] = hmac.new(secret, b"query_id=q1", sha256).hexdigest()
    return urlencode(fields)


class SudoLoginTest(unittest.TestCase):
    def test_unset_or_default_password_disables_login(self):
        self.assertEqual(build_sudoers("admin", ""), {})
        self.assertEqual(build_sudoers("admin", "admin"), {})
        self.assertEqual(build_sudoers("admin", "s3cret"), {"admin": "s3cret"})

    def test_password_check(self):
        with patch.dict(SUDOERS, {"boss": "رمز-s3cret"}, clear=True):
            self.assertTrue(authenticate_sudo("boss", "رمز-s3cret"))
            self.assertFalse(authenticate_sudo("boss", "wrong"))
            self.assertFalse(authenticate_sudo("nobody", "رمز-s3cret"))


class InitDataTest(unittest.TestCase):
    def test_signature_is_checked(self):
        self.assertTrue(validate_init_data("1:abc", signed_init_data("1:abc")))
        self.assertFalse(validate_init_data("1:abc", signed_init_data("2:xyz")))
        self.assertFalse(validate_init_data("1:abc", "query_id=q1&hash=%D8%B1"))

    def test_empty_bot_token_rejects_everything(self):
        self.assertFalse(validate_init_data("", signed_init_data("")))
        self.assertFalse(validate_init_data(None, signed_init_data("")))


if __name__ == "__main__":
    unittest.main()
