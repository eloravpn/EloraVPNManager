import unittest

from scripts.check_release_tag import previous_release

PUBLISHED = ["v1.9.4", "v1.27.3", "v1.27.0", "old", "v1.28.0-rc.1"]


class CheckReleaseTagTest(unittest.TestCase):
    def test_returns_the_newest_release_before_this_one(self):
        self.assertEqual(previous_release("v1.28.0", PUBLISHED), "v1.27.3")
        self.assertEqual(previous_release("v1.28.0-rc.1", PUBLISHED), "v1.27.3")
        self.assertEqual(previous_release("v1.28.0", []), "")

    def test_refuses_what_is_not_newer(self):
        for tag in ("v1.27.3", "v1.27.2", "v1.9.5", "v1.27.3-rc.1"):
            with self.subTest(tag), self.assertRaisesRegex(ValueError, "v1.27.3"):
                previous_release(tag, PUBLISHED)

    def test_refuses_other_names(self):
        for tag in (
            "1.28.0",
            "v1.28",
            "v1.28.0.1",
            "v1.028.0",
            "v1.28.0-beta",
            "v1.28.0-rc.1;id",
            "v1.28.0\n",
            "",
        ):
            with self.subTest(tag), self.assertRaisesRegex(ValueError, "vX.Y.Z"):
                previous_release(tag, PUBLISHED)


if __name__ == "__main__":
    unittest.main()
