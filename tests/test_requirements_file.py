import unittest
from pathlib import Path


class RequirementsFileTest(unittest.TestCase):
    def test_is_plain_utf8(self):
        data = Path("requirements.txt").read_bytes()
        self.assertFalse(data.startswith((b"\xff\xfe", b"\xfe\xff", b"\xef\xbb\xbf")))
        self.assertIn("fastapi==", data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
