import unittest
from datetime import datetime, timedelta

from sqlalchemy.orm import sessionmaker

from src.topup import flow, resume
from src.utils.telebot import KeyboardFactory
from tests.topup_db import make_engine


class TestResume(unittest.TestCase):
    def setUp(self):
        engine = make_engine()
        self.addCleanup(engine.dispose)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)

    def test_survives_the_receipt_step_and_outlives_it(self):
        resume.remember(self.db, 7, service_id=3, account_id=9)
        flow.set_step(self.db, 7, "customer", "UPLOAD_RECEIPT", {"amount": 5})
        flow.clear(self.db, 7, "customer")
        self.assertEqual(resume.buttons(self.db, 7)[0][0].token, "tu:buy:3:9")
        expires = self.db.get(flow.FlowState, (7, "resume")).expires_at
        self.assertGreater(expires, datetime.utcnow() + timedelta(days=6))

    def test_the_last_plan_wins_and_forget_removes_it(self):
        resume.remember(self.db, 7, service_id=3, account_id=9)
        resume.remember(self.db, 7, service_id=4)
        self.assertEqual(resume.buttons(self.db, 7)[0][0].token, "tu:buy:4:0")
        resume.forget(self.db, 7)
        self.assertIsNone(resume.buttons(self.db, 7))
        self.assertIsNone(resume.keyboard(self.db, 7))

    def test_stored_keyboard_becomes_a_telegram_button(self):
        resume.remember(self.db, 7, service_id=3)
        markup = KeyboardFactory.from_json_string(resume.keyboard(self.db, 7))
        self.assertEqual(markup.keyboard[0][0].callback_data, "tu:buy:3:0")


if __name__ == "__main__":
    unittest.main()
