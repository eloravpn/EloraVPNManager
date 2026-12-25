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


_AMOUNT = re.compile(r"([0-9][0-9,٬،\s]*?)\s*(هزار|میلیون)?\s*(تومان|تومن)?")
_GROUPED = re.compile(r"[0-9]+|[0-9]{1,3}(?:[,٬،][0-9]{3})+")
_UNITS = {"هزار": 1_000, "میلیون": 1_000_000}


def parse_toman_amount(text: str) -> Optional[int]:
    """Persian/Arabic digits, separators, and an optional «هزار»/«میلیون» and «تومان»
    («۵۰۰ هزار تومان» = 500000). Anything else, such as «ریال» or decimals, is None:
    money is never guessed. Before a unit, a separator must be real thousands grouping
    («1,5 میلیون» is not 15 million)."""
    if (
        len(text) > 40
    ):  # no real amount is this long; a long run of spaces would make the regex crawl
        return None
    cleaned = (
        text.translate(DIGITS)
        .replace("ي", "ی")
        .replace("ك", "ک")
        .replace("\u200c", " ")
        .strip()
    )
    found = _AMOUNT.fullmatch(cleaned)
    if not found:
        return None
    number, unit = found.group(1).strip(), found.group(2)
    if unit and not _GROUPED.fullmatch(number):
        return None
    value = int(re.sub(r"[,٬،\s]", "", number)) * _UNITS.get(unit, 1)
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
