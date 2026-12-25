import re
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs" / "deployment"


class MoveGuideTest(unittest.TestCase):
    def test_both_languages_have_the_same_commands(self):
        english, persian = (
            re.findall(
                r"^```bash\n(.*?)^```",
                (DOCS / name).read_text(encoding="utf-8"),
                re.MULTILINE | re.DOTALL,
            )
            for name in ("migrate-to-docker.md", "migrate-to-docker.fa.md")
        )
        self.assertGreater(len(english), 5)
        self.assertEqual(english, persian)
