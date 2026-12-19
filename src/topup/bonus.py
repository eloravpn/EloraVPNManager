from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class BonusRule:
    threshold: Optional[int]  # Toman; None = no bonus
    percent: Optional[int]  # whole percent, 0..100; None or 0 = no bonus


def calculate_bonus(final_amount: int, rule: BonusRule) -> int:
    """Bonus in whole Tomans, computed on the admin-approved amount."""
    if final_amount <= 0:
        raise ValueError("final_amount must be positive")
    if rule.threshold is None or not rule.percent:
        return 0
    if final_amount <= rule.threshold:  # strictly "exceeds"
        return 0
    return final_amount * rule.percent // 100  # floor, integers only


DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


_AMOUNT = re.compile(r"([0-9]+)(هزار|میلیون)?(تومان|تومن)?")
_UNITS = {"هزار": 1_000, "میلیون": 1_000_000}


def parse_toman_amount(text: str) -> Optional[int]:
    """Persian/Arabic digits, separators, and an optional «هزار»/«میلیون» and «تومان»
    («۵۰۰ هزار تومان» = 500000). Anything else, such as «ریال» or decimals, is None:
    money is never guessed."""
    cleaned = re.sub(r"[\s,٬،\u200c]", "", text.translate(DIGITS).replace("ي", "ی").replace("ك", "ک"))
    found = _AMOUNT.fullmatch(cleaned)
    if not found:
        return None
    value = int(found.group(1)) * _UNITS.get(found.group(2), 1)
    return value if 0 < value < 10**12 else None  # same 12-digit limit, on the result


def parse_whole_number(text: str) -> Optional[int]:
    """Like parse_toman_amount, but 0 is valid. None = invalid."""
    cleaned = (
        text.translate(DIGITS)
        .replace(",", "")
        .replace("٬", "")
        .replace(" ", "")
        .strip()
    )
    if not cleaned.isdigit() or len(cleaned) > 12:
        return None
    return int(cleaned)
