"""What an edit changed. Values are shown only for the fields listed here as shown;
the rest may hold a secret or private text, so only their names are kept."""

from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

FIELDS: Dict[str, Tuple[str, str]] = {  # subject: (shown, named only)
    "customer": (
        "username first_name last_name telegram_username enable banned "
        "force_join_channel",
        "description phone_number telegram_chat_id",
    ),
    "account": (
        "email host_zone_id service_title data_limit ip_limit started_at expired_at "
        "enable",
        "uuid user_title",
    ),
    "order": (
        "status account_id service_id duration data_limit ip_limit total "
        "total_discount_amount",
        "",
    ),
    "payment": ("status total method payment_account_id paid_at verify", ""),
    "service": (
        "name duration data_limit ip_limit price discount enable host_zones",
        "",
    ),
    "payment_account": (
        "user_id bank_name enable min_payment_for_bot max_daily_transactions "
        "min_payment_amount max_daily_amount bonus_threshold bonus_percent",
        "card_number account_number shaba owner_name owner_family payment_notice",
    ),
    "host": (
        "name host_zone_id port enable master type",
        "domain ip username password api_path",
    ),
    "zone": ("name description max_account enable", ""),
    "inbound": (
        "remark host_id port enable develop security type",
        "domain request_host sni address path key flow",
    ),
    "inbound_config": (
        "remark inbound_id port enable develop security network type",
        "domain host sni address path pbk sid spx finger_print alpn",
    ),
    "discount": (
        "name discount_type discount_value max_discount starts_at ends_at all_services "
        "min_order_amount max_order_amount min_total_spent max_total_spent "
        "min_purchases max_purchases min_balance max_balance min_member_days "
        "max_member_days channel stacks_with_service_discount max_uses "
        "max_uses_per_user valid_days",
        "",
    ),
    "auto_message": ("enabled offer_id days repeat_days daily_limit", "message"),
    "notification": ("approve status type level", "message keyboard photo_url"),
}


def snapshot(subject: str, row: Any) -> dict:
    """The listed fields of a row now, to compare with after the edit."""
    values = {}
    for name in " ".join(FIELDS[subject]).split():
        if hasattr(row, name):
            value = getattr(row, name)
            if name == "host_zones":
                value = sorted(zone.id for zone in value)
            values[name] = value
    return values


def _same(old: Any, new: Any) -> bool:
    # the panel sends dates back in milliseconds, the database keeps microseconds
    if (
        isinstance(old, datetime)
        and isinstance(new, datetime)
        and old.tzinfo == new.tzinfo
    ):
        return abs(old - new) < timedelta(seconds=1)
    return old == new


def diff(subject: str, before: dict, after: Any) -> dict:
    """{"changed": {field: [old, new]}, "also_changed": [field]}, or {} for no change."""
    if not isinstance(after, dict):
        after = snapshot(subject, after)
    shown = FIELDS[subject][0].split()
    different = [n for n in before if n in after and not _same(before[n], after[n])]
    changed = {n: [before[n], after[n]] for n in different if n in shown}
    named = [n for n in different if n not in shown]
    result: Dict[str, Any] = {}
    if changed:
        result["changed"] = changed
    if named:
        result["also_changed"] = named
    return result


def take(changes: dict, field: str) -> Optional[list]:
    """Move one field out of a diff, for a change that is an event of its own."""
    changed = changes.get("changed", {})
    values = changed.pop(field, None)
    if not changed:
        changes.pop("changed", None)
    return values
