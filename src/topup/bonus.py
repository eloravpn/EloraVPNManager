from __future__ import annotations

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


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_toman_amount(text: str) -> Optional[int]:
    """Accepts Persian/Arabic digits and thousands separators. None = invalid."""
    cleaned = (
        text.translate(_DIGITS)
        .replace(",", "")
        .replace("٬", "")
        .replace(" ", "")
        .strip()
    )
    if not cleaned.isdigit() or len(cleaned) > 12:
        return None
    value = int(cleaned)
    return value if value > 0 else None


def parse_whole_number(text: str) -> Optional[int]:
    """Like parse_toman_amount, but 0 is valid. None = invalid."""
    cleaned = (
        text.translate(_DIGITS)
        .replace(",", "")
        .replace("٬", "")
        .replace(" ", "")
        .strip()
    )
    if not cleaned.isdigit() or len(cleaned) > 12:
        return None
    return int(cleaned)
