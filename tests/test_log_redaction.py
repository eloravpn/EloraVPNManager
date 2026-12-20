"""Bot tokens never reach formatted log output, whichever logger wrote the line."""

import importlib
import io
import logging
import sys
import traceback
import unittest

import requests
import telebot  # noqa: F401  creates the "TeleBot" logger with its own handler
from uvicorn.logging import AccessFormatter

from src.logger import logger

SECRET = "AAFakeFakeFake_Fake-FakeFakeFakeFake123"
TOKEN = f"1234567890:{SECRET}"
URL = f"HTTPSConnectionPool: /bot{TOKEN}/getUpdates failed"


class BadText:
    def __str__(self):
        raise ValueError(URL)

    __repr__ = __str__


class LogRedactionTest(unittest.TestCase):
    def capture(self, log, action, formatter=None):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(formatter or logging.Formatter("%(message)s"))
        own, propagate, level = log.handlers[:], log.propagate, log.level
        log.handlers, log.propagate = [handler], False
        log.setLevel(logging.DEBUG)
        try:
            action()
        finally:
            log.handlers, log.propagate = own, propagate
            log.setLevel(level)
        text = stream.getvalue()
        self.assertNotIn(SECRET, text)
        return text

    def test_root_logger_with_an_error_as_message(self):
        error = requests.exceptions.ConnectionError(URL)
        text = self.capture(logging.getLogger(), lambda: logging.error(error))
        self.assertEqual(
            text, "HTTPSConnectionPool: /bot<redacted>/getUpdates failed\n"
        )

    def test_exception_with_a_chained_connection_error(self):
        def action():
            try:
                try:
                    raise requests.exceptions.ConnectionError(URL)
                except requests.exceptions.ConnectionError as error:
                    raise RuntimeError("send failed") from error
            except RuntimeError:
                logger.exception("top-up %s", 7)

        text = self.capture(logger, action)
        self.assertTrue(text.startswith("top-up 7\nTraceback"))
        self.assertIn("ConnectionError: HTTPSConnectionPool: /bot<redacted>/", text)
        self.assertIn("direct cause", text)
        self.assertIn("RuntimeError: send failed", text)

    def test_telebot_logger_with_args_and_a_formatted_traceback(self):
        log = logging.getLogger("TeleBot")

        def action():
            try:
                raise requests.exceptions.ConnectionError(URL)
            except requests.exceptions.ConnectionError as error:
                log.error("Infinity polling exception: %s", str(error))
                log.error("Exception traceback:\n%s", traceback.format_exc())

        # the formatter TeleBot itself installs
        text = self.capture(log, action, telebot.formatter)
        self.assertIn("Infinity polling exception: HTTPSConnectionPool", text)
        self.assertIn("Exception traceback:\nTraceback", text)
        self.assertEqual(text.count("/bot<redacted>/"), 2)

    def test_mismatched_args_keep_the_line(self):
        text = self.capture(logger, lambda: logger.error("send %s %s", URL))
        self.assertIn("send %s %s", text)
        self.assertIn("/bot<redacted>/getUpdates failed", text)
        text = self.capture(logger, lambda: logger.error("no place", TOKEN, 5))
        self.assertIn("no place", text)
        self.assertIn("5", text)

    def test_text_that_cannot_be_made_never_raises_or_loses_the_line(self):
        text = self.capture(logger, lambda: logger.error("send %s", BadText()))
        self.assertIn("send %s", text)
        self.assertTrue(self.capture(logger, lambda: logger.error(BadText())))

    def test_bare_encoded_and_repr_tokens(self):
        error = requests.exceptions.ConnectionError(URL)
        for args in (
            ("token %s.", TOKEN),
            ("url %s.", f"/file/bot{TOKEN.replace(':', '%3A')}/a"),
            ("error %r.", error),
            ("map %(t)s.", {"t": TOKEN}),
            (f"in the message {TOKEN} %s.", 1),
        ):
            with self.subTest(args=args[0]):
                text = self.capture(logger, lambda: logger.error(*args))
                self.assertIn("<redacted>", text)
                self.assertTrue(text.startswith(args[0][:3]))

    def test_an_access_line_keeps_the_args_its_formatter_needs(self):
        log = logging.getLogger("uvicorn.access")
        text = self.capture(
            log,
            lambda: log.info(
                '%s - "%s %s HTTP/%s" %d', "ip", "GET", f"/bot{TOKEN}/x", "1.1", 404
            ),
            AccessFormatter("%(client_addr)s %(request_line)s", use_colors=False),
        )
        self.assertEqual(text, "ip GET /bot<redacted>/x HTTP/1.1\n")

    def test_normal_lines_are_unchanged(self):
        for args in (
            ("plain 100%",),
            ("order %s at %s", 1234567890, "12:30:45"),
            ("button %s", "buy_service_step_2:1234567890:0"),
            ("bot12:30 %(a)s", {"a": 1}),
        ):
            text = self.capture(logger, lambda: logger.info(*args))
            record = logging.LogRecord("x", 20, "", 0, args[0], args[1:], None)
            self.assertEqual(text, record.getMessage() + "\n")

    def test_a_normal_record_keeps_its_exception(self):
        try:
            raise ValueError("plain")
        except ValueError:
            with self.assertLogs(logger) as logs:
                logger.exception("x")
        self.assertIsInstance(logs.records[0].exc_info[1], ValueError)

    def test_loading_the_module_again_does_not_wrap_twice(self):
        before = logging.getLogRecordFactory()
        self.assertIsNot(before, logging.LogRecord)
        importlib.reload(sys.modules["src.logger"])  # src.logger is the object
        self.assertIs(logging.getLogRecordFactory(), before)


if __name__ == "__main__":
    unittest.main()
