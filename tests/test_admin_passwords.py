import unittest

from src.admins.passwords import (
    check_password,
    hash_password,
    password_problem,
    temporary_password,
)


class PasswordsTest(unittest.TestCase):
    def test_only_the_right_password_passes(self):
        hashed = hash_password("correct horse 1")
        self.assertTrue(check_password("correct horse 1", hashed))
        self.assertFalse(check_password("correct horse 2", hashed))

    def test_sign_in_input_never_raises(self):
        hashed = hash_password("correct horse 1")
        for typed in ("رمز" * 40, "x" * 73, "a\0b", "\ud800", ""):
            self.assertFalse(check_password(typed, hashed))
            self.assertFalse(check_password(typed, None))

    def test_bytes_past_72_are_not_ignored(self):
        hashed = hash_password("x" * 72)
        self.assertTrue(check_password("x" * 72, hashed))
        self.assertFalse(check_password("x" * 73, hashed))

    def test_rules(self):
        self.assertIsNotNone(password_problem("رمزعبورمن", "sara"))  # 9, in 18 bytes
        self.assertIsNone(password_problem("رمز عبور تازه من", "sara"))
        self.assertIsNone(password_problem("correct horse 1", "sara"))
        for bad in (
            "short",
            "x" * 73,
            "a\0" * 8,
            "sara.karimi.1",
            "Password1234",
            "\ud800" * 12,
        ):
            self.assertIsNotNone(password_problem(bad, "Sara.Karimi.1"), bad.encode)

    def test_temporary_passwords_differ_and_meet_the_rules(self):
        first, second = temporary_password(), temporary_password()
        self.assertNotEqual(first, second)
        self.assertEqual(len(first), 20)
        self.assertIsNone(password_problem(first, "sara"))


if __name__ == "__main__":
    unittest.main()
