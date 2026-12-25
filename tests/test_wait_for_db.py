import runpy
import unittest

wait = runpy.run_path("docker/wait_for_db.py")["wait"]


class WaitForDbTest(unittest.TestCase):
    def test_returns_when_the_database_answers(self):
        self.assertIsNone(wait("sqlite://", seconds=0))

    def test_gives_up_with_the_address_but_not_the_password(self):
        url = "postgresql://elora:hidden@127.0.0.1:1/elora_db"
        message = wait(url, seconds=0)
        self.assertIn("Database 127.0.0.1:1/elora_db did not answer", message)
        self.assertNotIn("hidden", message)

    def test_does_not_start_the_app(self):
        with open("docker/wait_for_db.py", encoding="utf-8") as script:
            self.assertNotIn("src", script.read())


if __name__ == "__main__":
    unittest.main()
