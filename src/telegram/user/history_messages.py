"""Texts of the history screens. No handlers here (see history_handlers.py)."""

TITLE_TX = "💰 <b>تغییرات موجودی</b>\n\nموجودی فعلی: <b>{balance}</b> تومان"
TITLE_ORDERS = "🧾 <b>سفارش‌های اخیر</b>"
TITLE_PAYMENTS = "💳 <b>پرداخت‌های اخیر</b>"
EMPTY = "موردی برای نمایش نیست."
NO_SERVICE = "سرویس حذف‌شده"
FOOTER = "۱۰ مورد آخر، از جدید به قدیم."
NOT_CHANGED = "اطلاعات تغییری نکرده است."
FAILED = "⚠️ نمایش سوابق انجام نشد. کمی بعد دوباره تلاش کنید."
NO_DATE = "-"

# every enum value needs a label: the tests check this
TX_TYPE = {
    "PAYMENT": "شارژ حساب",
    "ORDER": "خرید سرویس",
    "BONUS": "هدیه و اعتبار",
    "ADJUSTMENT": "اصلاح موجودی",
}
ORDER_STATUS = {
    "OPEN": "باز",
    "PENDING": "در انتظار پرداخت",
    "CANCELED": "لغو شده",
    "PAID": "پرداخت‌شده، منتظر فعال‌سازی",
    "COMPLETED": "انجام شده",
}
PAYMENT_STATUS = {
    "PENDING": "در انتظار بررسی",
    "CANCELED": "رد یا لغو شده",
    "PAID": "تأیید شده",
}

TX_LINE = "{kind}: <b>{amount}</b> تومان | {date}{ref}"
ORDER_LINE = "سفارش #{id}: {status} | {total} تومان | {date}\n   {service}"
PAYMENT_LINE = "پرداخت #{id}: {status} | {total} تومان | {date}"
PAYMENT_REASON = "\n   دلیل: {reason}"
REF_ORDER = " | سفارش #{id}"
REF_PAYMENT = " | پرداخت #{id}"

BTN_TX = "💰 تغییرات موجودی"
BTN_ORDERS = "🧾 سفارش‌ها"
BTN_PAYMENTS = "💳 پرداخت‌ها"
