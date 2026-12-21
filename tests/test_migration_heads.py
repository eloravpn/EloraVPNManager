import unittest

from alembic.config import Config
from alembic.script import ScriptDirectory


class MigrationHeadsTest(unittest.TestCase):
    def test_there_is_one_head(self):
        # install.sh runs `alembic upgrade head`, which refuses to pick between two
        heads = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
        self.assertEqual(len(heads), 1, heads)


if __name__ == "__main__":
    unittest.main()
