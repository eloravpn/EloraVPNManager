import logging
import re

# A bot token in a Telegram URL ("bot<id>:<secret>"), or a full-length one on its own.
_BOT_TOKEN = re.compile(
    r"(bot)\d{5,}(?::|%3A)[A-Z0-9_-]{10,}" r"|(?<!\d)\d{5,}(?::|%3A)[A-Z0-9_-]{30,}",
    re.IGNORECASE,
)


def _redact(text: str) -> str:
    return _BOT_TOKEN.sub(lambda match: (match.group(1) or "") + "<redacted>", text)


def _redact_arg(arg):
    text = str(arg)
    clean = _redact(text)
    return arg if clean == text else clean


def _redact_message(record: logging.LogRecord) -> None:
    try:
        text = record.getMessage()
    except Exception:
        # args that do not fit: logging would drop the line and print the raw args
        try:
            record.msg = _redact(f"{record.msg} {record.args!r}")
        except Exception:
            # an argument has no text either; a message that is a str still has
            record.msg = (
                _redact(record.msg)
                if isinstance(record.msg, str)
                else "unprintable log message"
            )
        record.args = ()
        return
    clean = _redact(text)
    if clean == text:
        return
    if isinstance(record.args, tuple):
        # keep the args apart if possible: uvicorn's access formatter reads them
        try:
            record.msg = _redact(str(record.msg))
            record.args = tuple(_redact_arg(arg) for arg in record.args)
            if record.getMessage() == clean:
                return
        except Exception:
            pass
    record.msg, record.args = clean, ()


def _redact_exception(record: logging.LogRecord) -> None:
    if not record.exc_info:
        return
    try:
        text = logging.Formatter().formatException(record.exc_info)
        clean = _redact(text)
        if clean == text:
            return
    except Exception:
        clean = "unprintable exception"
    # formatters print exc_text as it is; without exc_info none can format it again
    record.exc_text, record.exc_info = clean, None


def _install_redaction() -> None:
    """One place for every logger, TeleBot's own included: each record is made here."""
    make_record = logging.getLogRecordFactory()
    if getattr(make_record, "redacts_bot_tokens", False):
        return

    def factory(*args, **kwargs):
        record = make_record(*args, **kwargs)
        _redact_message(record)
        _redact_exception(record)
        return record

    factory.redacts_bot_tokens = True
    logging.setLogRecordFactory(factory)


_install_redaction()

# Initialize logger once
logger = logging.getLogger("uvicorn.default")
