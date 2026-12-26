"""Persian texts for discount codes in the bot. All are HTML, never Markdown."""

from src.discount.schemas import DiscountReason as R

REASONS = {
    R.not_found: "این کد معتبر نیست.",
    R.paused: "این کد در حال حاضر غیرفعال است.",
    R.not_started: "زمان استفاده از این کد هنوز شروع نشده است.",
    R.ended: "مهلت استفاده از این کد تمام شده است.",
    R.used_up: "ظرفیت استفاده از این کد تکمیل شده است.",
    R.already_used: "شما قبلاً از این کد استفاده کرده‌اید.",
    R.wrong_service: "این کد برای این سرویس قابل استفاده نیست.",
    R.order_too_low: "مبلغ این سرویس کمتر از حداقل مبلغ مجاز برای این کد است.",
    R.order_too_high: "مبلغ این سرویس بیشتر از حداکثر مبلغ مجاز برای این کد است.",
    R.first_purchase_only: "این کد فقط برای اولین خرید قابل استفاده است.",
    R.purchase_count: "تعداد خریدهای قبلی شما با شرایط این کد سازگار نیست.",
    R.total_spent: "مجموع خریدهای قبلی شما با شرایط این کد سازگار نیست.",
    R.balance: "موجودی حساب شما با شرایط این کد سازگار نیست.",
    R.member_days: "مدت عضویت شما با شرایط این کد سازگار نیست.",
    R.channel_required: "برای استفاده از این کد باید ابتدا در کانال ما عضو شوید.",
    R.channel_unknown: "فعلاً امکان بررسی عضویت شما در کانال نیست. لطفاً کمی بعد دوباره تلاش کنید.",
    R.not_with_service_discount: "این کد روی سرویس‌هایی که تخفیف دارند قابل استفاده نیست.",
    R.free_service: "این کد روی سرویس رایگان قابل استفاده نیست.",
}

SAVED = (
    "✅ کد تخفیف <code>{code}</code> ({offer}) ذخیره شد.\n\n"
    "هنگام خرید سرویس، تخفیف به‌طور خودکار اعمال می‌شود."
)
NOT_SAVED = "⚠️ {reason}"
TOO_MANY_TRIES = "تعداد تلاش‌ها زیاد بود. لطفاً ۱۰ دقیقه دیگر دوباره امتحان کنید."
SAVE_FAILED = "ثبت کد با خطا روبه‌رو شد. لطفاً کمی بعد دوباره تلاش کنید."
SAVED_REMINDER = (
    "🎟 کد تخفیف <code>{code}</code> برای شما ذخیره شده است و هنگام خرید اعمال می‌شود."
)

ASK_CODE = "🎟 کد تخفیف خود را بفرستید.\n\nبرای لغو، «انصراف» را بفرستید."
CODE_CANCELLED = "وارد کردن کد تخفیف لغو شد."

CONFIRM_TITLE = "✴️ شما در حال خرید <b>{name}</b> هستید."
LINE_PRICE = "قیمت: {amount} تومان"
LINE_SERVICE_DISCOUNT = "تخفیف سرویس: {amount} تومان"
LINE_CODE_DISCOUNT = "🎟 تخفیف کد <code>{code}</code>: {amount} تومان"
LINE_PAYABLE = "✅ مبلغ قابل پرداخت: <b>{amount} تومان</b>"
CONFIRM_FOOTER = (
    "با تأیید شما، این مبلغ از موجودی حساب کم می‌شود و سرویس فعال یا رزرو می‌شود."
)
NOT_APPLIED = "⚠️ کد تخفیف <code>{code}</code> برای این خرید اعمال نشد: {reason}"
PRICE_CHANGED = (
    "⚠️ مبلغ قابل پرداخت تغییر کرد. لطفاً مبلغ جدید را بررسی و دوباره تأیید کنید."
)

BTN_HAVE_CODE = "🎟 کد تخفیف دارم"
BTN_REMOVE_CODE = "🗑 حذف کد تخفیف"
BTN_JOIN = "📣 عضویت در کانال"
BTN_BUY = "🛍 خرید سرویس"
BTN_RENEW = "🔄 تمدید سرویس"
RENEW_UNAVAILABLE = (
    "این سرویس برای تمدید با این کد در دسترس نیست. می‌توانید سرویس جدید تهیه کنید."
)

NO_BALANCE = (
    "⚠️ موجودی حساب شما کافی نیست.\n\n"
    "✴️ <b>{name}</b>\n"
    "مبلغ قابل پرداخت: <b>{payable} تومان</b>\n"
    "موجودی حساب شما: {balance} تومان\n"
    "💰 مبلغ موردنیاز برای افزایش موجودی: <b>{need} تومان</b>"
)
NO_BALANCE_CODE = (
    "🎟 با کد تخفیف <code>{code}</code> این مبلغ محاسبه شده و کد شما ذخیره شده است."
)
BALANCE_CHANGED = (
    "ℹ️ موجودی حساب شما تغییر کرد. لطفاً خرید را دوباره بررسی و تأیید کنید."
)
LINE_LIMITED = "ظرفیت استفاده از این کد محدود است و ممکن است پیش از خرید شما تمام شود."
LINE_UNTIL = "🕒 اعتبار کد تا {until} است."
LINE_BALANCE = "موجودی حساب شما: {balance} تومان"
LINE_DURATION = "📅 مدت: {days} روز"
LINE_VOLUME = "📦 حجم: {volume}"
LINE_DEVICES = "📱 تعداد دستگاه: {devices}"
LINE_NEW = "🆕 سرویس جدید"
LINE_RENEW = "🔄 تمدید یا رزرو برای: {detail}"
LINE_MISSING = "💰 برای خرید، موجودی خود را {need} تومان افزایش دهید."
BTN_TOPUP = "💰 افزایش موجودی"
BTN_BACK = "↩️ بازگشت"
ACCOUNT_REFUSED = (
    "این سرویس برای شما در دسترس نیست. لطفاً از «سرویس‌های من» دوباره اقدام کنید."
)
PRICE_LIST_TITLE = "💲 تعرفه سرویس‌ها"
PRICE_LIST_ITEM = (
    "✴️ <b>{name}</b>\n{days} روز | حجم: {volume} | دستگاه: {devices}\n💵 {price} تومان"
)
PRICE_LIST_FOOTER = "برای خرید، دکمه زیر را بزنید."

ORDER_SAVED = "🎟 با کد تخفیف {amount} تومان صرفه‌جویی کردید."
