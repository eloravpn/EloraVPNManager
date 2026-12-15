from enum import Enum
from typing import Dict


class AutoMessageKind(str, Enum):
    renew_early = "renew_early"
    test_to_paid = "test_to_paid"
    win_back = "win_back"


RENEW_EARLY_MESSAGE = """سلام {first_name}
کمتر از {days_left} روز تا پایان سرویس {service_name} شما باقی مانده است.
اگر همین حالا تمدید کنید، با کد زیر تخفیف می‌گیرید:
<code>{discount_code}</code>
بسته جدید بعد از پایان سرویس فعلی شروع می‌شود و هیچ روزی از دست نمی‌رود."""

TEST_TO_PAID_MESSAGE = """سلام {first_name}
امیدواریم از سرویس رایگان راضی بوده باشید.
برای اولین خریدتان این کد تخفیف را هدیه بگیرید:
<code>{discount_code}</code>"""

WIN_BACK_MESSAGE = """سلام {first_name}
مدتی است که سرویس فعالی ندارید و جای شما خالی است.
این کد تخفیف فقط برای شماست:
<code>{discount_code}</code>"""

# spec sections 6 and 7; the migration keeps its own literal copy
DEFAULTS: Dict[AutoMessageKind, dict] = {
    AutoMessageKind.renew_early: dict(
        days=3, repeat_days=None, daily_limit=100, message=RENEW_EARLY_MESSAGE
    ),
    AutoMessageKind.test_to_paid: dict(
        days=1, repeat_days=None, daily_limit=100, message=TEST_TO_PAID_MESSAGE
    ),
    AutoMessageKind.win_back: dict(
        days=30, repeat_days=90, daily_limit=100, message=WIN_BACK_MESSAGE
    ),
}
