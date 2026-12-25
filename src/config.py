import logging
import secrets
from typing import NamedTuple, Optional

import requests
from decouple import config
from dotenv import load_dotenv

from src.config_setting.utils import get_setting

load_dotenv()

# Disable IPv6
requests.packages.urllib3.util.connection.HAS_IPV6 = False

DEBUG = config("DEBUG", default=False, cast=bool)
# set in the image: Caddy and Compose own the address, the port and HTTPS there
IN_DOCKER = config("ELORA_DOCKER", default=False, cast=bool)
# only from the environment, never saved: for tests and for a second copy of the
# app next to the live one. No scheduled jobs and no bots, whatever tokens it has.
CHECK_MODE = config("ELORA_CHECK_MODE", default=False, cast=bool)
DOCS = config("DOCS", default=False, cast=bool)
# Set log level based on python logging module
LOG_LEVEL = config("LOG_LEVEL", default=logging.INFO, cast=int)

SERVER_IP = "127.0.0.1"

if not DEBUG:
    try:
        SERVER_IP = requests.get("https://api.ipify.org", timeout=5).text.strip()
    except requests.exceptions.RequestException:
        print("Failed to get SERVER_IP, using 127.0.0.1 instead")
        SERVER_IP = "127.0.0.1"

UVICORN_HOST = get_setting("UVICORN_HOST", default="0.0.0.0")
UVICORN_PORT = get_setting("UVICORN_PORT", cast=int, default=8000)
CUSTOM_BASE_URL = get_setting("CUSTOM_BASE_URL", cast=str, default=None)
UVICORN_UDS = config("UVICORN_UDS", default=None)
UVICORN_SSL_CERTFILE = get_setting("UVICORN_SSL_CERTFILE", default=None)
UVICORN_SSL_KEYFILE = get_setting("UVICORN_SSL_KEYFILE", default=None)


class ServerSettings(NamedTuple):
    host: str
    port: int
    uds: Optional[str]
    certfile: Optional[str]
    keyfile: Optional[str]
    reload: bool


def server_settings(in_docker: bool, debug: bool) -> ServerSettings:
    """Where the web server listens. In Docker, saved settings do not apply."""
    if in_docker:
        return ServerSettings("0.0.0.0", 8000, None, None, None, False)
    return ServerSettings(
        host="127.0.0.1" if debug else UVICORN_HOST,
        port=UVICORN_PORT,
        uds=(UVICORN_UDS or "").strip() or None,
        certfile=UVICORN_SSL_CERTFILE,
        keyfile=UVICORN_SSL_KEYFILE,
        reload=debug,
    )


TELEGRAM_API_TOKEN = get_setting("TELEGRAM_API_TOKEN", cast=str, default=None)
TELEGRAM_PAYMENT_API_TOKEN = get_setting(
    "TELEGRAM_PAYMENT_API_TOKEN", cast=str, default=None
)
TELEGRAM_ADMIN_ID = get_setting("TELEGRAM_ADMIN_ID", cast=int, default=0)
TELEGRAM_ADMIN_USER_NAME = get_setting("TELEGRAM_ADMIN_USER_NAME", default=None)
BOT_USER_NAME = get_setting("BOT_USER_NAME", default="")
TELEGRAM_CHANNEL = get_setting("TELEGRAM_CHANNEL", default=None)
TELEGRAM_PROXY_URL = get_setting("TELEGRAM_PROXY_URL", default=None)

# Bot URLS

TELEGRAM_CHANNEL_URL = get_setting("TELEGRAM_CHANNEL_URL", default="")
IPHONE_HELP_POST_URL = get_setting("IPHONE_HELP_POST_URL", default="")
ANDROID_HELP_POST_URL = get_setting("ANDROID_HELP_POST_URL", default="")
WINDOWS_HELP_POST_URL = get_setting("WINDOWS_HELP_POST_URL", default="")
MAC_HELP_POST_URL = get_setting("MAC_HELP_POST_URL", default="")
CUSTOMER_GUIDE_URL = get_setting("CUSTOMER_GUIDE_URL", default="")

TEST_ACCOUNT_EMAIL_PREFIX = config("TEST_ACCOUNT_EMAIL_PREFIX", default="test_")
TEST_ACCOUNT_LIMIT_INTERVAL_DAYS = config(
    "TEST_ACCOUNT_LIMIT_INTERVAL_DAYS", cast=int, default=3
)
TEST_ACCOUNT_DATA_LIMIT = config("TEST_ACCOUNT_DATA_LIMIT", cast=int, default=524288000)
TEST_ACCOUNT_DURATION_DAY_LIMIT = config(
    "TEST_ACCOUNT_DURATION_DAY_LIMIT", cast=int, default=3
)
TEST_ACCOUNT_HOST_ZONE_ID = config("TEST_ACCOUNT_HOST_ZONE_ID", cast=int, default=1)

TEST_SERVICE_ID = get_setting("TEST_SERVICE_ID", cast=int, default=0)

JWT_ACCESS_TOKEN_EXPIRE_MINUTES = config(
    "JWT_ACCESS_TOKEN_EXPIRE_MINUTES", cast=int, default=1440
)

JWT_SECRET_KEY = config("JWT_SECRET_KEY", default="")
# Short values are guessable (e.g. a placeholder copied from the docs).
if len(JWT_SECRET_KEY) < 32:
    # A random key keeps old installs booting; it never falls back to a known value.
    logging.getLogger(__name__).warning(
        "JWT_SECRET_KEY is unset or under 32 characters: using a random key, "
        "so admin sessions end on every restart."
    )
    JWT_SECRET_KEY = secrets.token_hex(32)


def build_sudoers(username: str, password: str) -> dict:
    """USERNAME: PASSWORD. Empty for an unset or default password: no sudo login."""
    if password in ("", "admin"):
        logging.getLogger(__name__).warning(
            "Admin login is disabled: set SUDO_PASSWORD in .env to something "
            "other than 'admin' and restart."
        )
        return {}
    return {username: password}


SUDOERS = build_sudoers(
    config("SUDO_USERNAME", default="admin"), config("SUDO_PASSWORD", default="")
)

SUBSCRIPTION_BASE_URL = get_setting(
    "SUBSCRIPTION_BASE_URL", default="https://localhost:8000/api/sub"
)
SUBSCRIPTION_PROFILE_UPDATE_INTERVAL = get_setting(
    "SUBSCRIPTION_PROFILE_UPDATE_INTERVAL", cast=int, default=12
)
SUBSCRIPTION_SUPPORT_URL = get_setting("SUBSCRIPTION_SUPPORT_URL", default="")

AVAILABLE_SERVICES = config("AVAILABLE_SERVICES", default="").split(",")

X_UI_REQUEST_TIMEOUT = config("X_UI_REQUEST_TIMEOUT", cast=int, default=20)
X_UI_VERIFY_SSL = config("X_UI_VERIFY_SSL", cast=bool, default=False)

XUI_DB_PATH = config("XUI_DB_URL", default="./x-ui.db")
OLD_BOT_DB_PATH = config("OLD_BOT_DB_PATH", default="./v2raybot.sqlite3")

ENABLE_SYNC_ACCOUNTS = config("ENABLE_SYNC_ACCOUNTS", cast=bool, default=True)
ENABLE_REMOVE_DISABLED_ACCOUNTS = config(
    "ENABLE_REMOVE_DISABLED_ACCOUNTS", cast=bool, default=False
)
REMOVE_DISABLED_ACCOUNTS_LAST_DAYS = config(
    "REMOVE_DISABLED_ACCOUNTS_LAST_DAYS", cast=int, default=1
)
REMOVE_UNUSED_TEST_ACCOUNTS_LAST_DAYS = config(
    "REMOVE_UNUSED_TEST_ACCOUNTS_LAST_DAYS", cast=int, default=1
)
REMOVE_DISABLED_ACCOUNTS_JOB_INTERVAL = config(
    "REMOVE_DISABLED_ACCOUNTS_JOB_INTERVAL", cast=int, default=86400
)

ENABLE_NOTIFICATION_SEND_PENDING_JOBS = config(
    "ENABLE_NOTIFICATION_SEND_PENDING_JOBS", cast=bool, default=True
)
ENABLE_NOTIFICATION_JOBS = config("ENABLE_NOTIFICATION_JOBS", cast=bool, default=True)
REVIEW_ACCOUNTS_INTERVAL = config("REVIEW_ACCOUNTS_INTERVAL", cast=int, default=60)
SEND_PENDING_NOTIFICATION_INTERVAL = config(
    "SEND_PENDING_NOTIFICATION_INTERVAL", cast=int, default=60
)

SEND_PENDING_NOTIFICATION_LIMIT = config(
    "SEND_PENDING_NOTIFICATION_LIMIT", cast=int, default=60
)
USED_TRAFFIC_NOTIFICATION_INTERVAL = config(
    "USED_TRAFFIC_NOTIFICATION_INTERVAL", cast=int, default=600
)
EXPIRE_TIME_NOTIFICATION_INTERVAL = config(
    "EXPIRE_TIME_NOTIFICATION_INTERVAL", cast=int, default=10800
)
SYNC_ACCOUNTS_INTERVAL = config("SYNC_ACCOUNTS_INTERVAL", cast=int, default=60)
SYNC_ACCOUNTS_TRAFFIC_INTERVAL = config(
    "SYNC_ACCOUNTS_TRAFFIC_INTERVAL", cast=int, default=600
)
GLOBAL_TRAFFIC_RATIO = config("GLOBAL_TRAFFIC_RATIO", cast=float, default=1.0)

ENABLE_ORDER_JOBS = config("ENABLE_ORDER_JOBS", cast=bool, default=True)

PROCESS_PAID_ORDERS_INTERVAL = config(
    "PROCESS_PAID_ORDERS_INTERVAL", cast=int, default=60
)

CLUB_SCORE_PRICE = config("CLUB_SCORE_PRICE", cast=int, default=1000)

REFERRAL_SCORE_0_TO_30 = config("REFERRAL_SCORE_0_TO_30", cast=int, default=5)
REFERRAL_SCORE_30_TO_80 = config("REFERRAL_SCORE_30_TO_80", cast=int, default=15)
REFERRAL_SCORE_80_TO_1000 = config("REFERRAL_SCORE_80_TO_1000", cast=int, default=25)

REFERRAL_ORDER_SCORE_PERCENT = config(
    "REFERRAL_ORDER_SCORE_PERCENT", cast=int, default=5
)

CLUB_CAMPAIGN_RUN_CRON = config("CLUB_CAMPAIGN_RUN_CRON", cast=str, default="0 * * * *")

WEB_APP_URL = config("WEB_APP_URL", cast=str, default="")
