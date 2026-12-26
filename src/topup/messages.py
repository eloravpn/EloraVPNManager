import html

# Persian copy for the top-up bot. Customer and admin wording reviewed for native-level Persian.

# ---- customer ---------------------------------------------------------------
CHOOSE_DEST = "لطفاً حساب مقصد را برای واریز انتخاب کنید:"
NO_DESTINATION = (
    "در حال حاضر حساب مقصدی برای واریز فعال نیست. "
    "برای دریافت شماره کارت یا پرداخت به روش‌های جایگزین، به پشتیبانی پیام دهید."
)
SUPPORT_LINK = "💬 ارتباط با پشتیبانی"
ALREADY_OPEN = "شما یک درخواست شارژ در انتظار بررسی دارید. پس از بررسی، نتیجه برای شما ارسال می‌شود."
ACCOUNT_INFO_TITLE = "اطلاعات حساب مقصد"
ACCOUNT_COPY_HINT = "برای کپی هر شماره، روی آن ضربه بزنید."
ASK_AMOUNT = (
    "مبلغ واریزی را به تومان وارد کنید (مثال: 500000 یا «۵۰۰ هزار تومان»):\n"
    "برای لغو، «انصراف» را بفرستید."
)
MIN_AMOUNT_LINE = "حداقل مبلغ واریز: {minimum} تومان"
BONUS_HINT = "🎁 با شارژ بیش از {threshold} تومان، {percent}٪ بونس هدیه می‌گیرید."
BONUS_HINT_ANY = "🎁 با هر شارژ، {percent}٪ بونس هدیه می‌گیرید."
BAD_AMOUNT = (
    "مبلغ واردشده معتبر نیست. لطفاً مبلغ را به تومان و با عدد صحیح وارد کنید "
    "(مثال: 500000 یا «۵۰۰ هزار تومان»)."
)
AMOUNT_TOO_LOW = "مبلغ واردشده کمتر از حداقل مجاز است. حداقل مبلغ واریز {minimum} تومان است. لطفاً مبلغ دیگری وارد کنید."
ACCOUNT_UNAVAILABLE = (
    "این حساب مقصد دیگر در دسترس نیست. لطفاً با «💰 افزایش موجودی» دوباره شروع کنید."
)
AMOUNT_ACCEPTED = (
    "مبلغ ثبت‌شده: {amount} تومان\n"
    "حساب مقصد را در پیام بالا ببینید و دقیقاً همین مبلغ را واریز کنید. "
    "برای تغییر مبلغ، «انصراف» را بفرستید و دوباره «💰 افزایش موجودی» را بزنید.\n\n"
    "پس از واریز، تصویر یا فایل PDF رسید پرداخت را ارسال کنید."
)
RECEIPT_AWAITED = (
    "⏳ ربات هنوز منتظر رسید واریز {amount} تومان است.\n"
    "اگر این مبلغ را واریز کرده‌اید، دوباره واریز نکنید؛ فقط تصویر یا فایل PDF رسید را ارسال کنید.\n\n"
    "اگر هنوز واریز نکرده‌اید و می‌خواهید از ابتدا شروع کنید، «انصراف» را بفرستید "
    "و دوباره «💰 افزایش موجودی» را بزنید."
)
PLAN_UNAVAILABLE = (
    "این سرویس دیگر در دسترس نیست. لطفاً از منوی اصلی دوباره انتخاب کنید."
)
BAD_RECEIPT = (
    "فقط تصویر یا فایل PDF رسید پرداخت پذیرفته می‌شود. "
    "لطفاً تصویر یا فایل PDF رسید را ارسال کنید."
)
RECEIPT_TOO_LARGE = "حجم فایل رسید بیشتر از ۱۰ مگابایت است. لطفاً فایل کوچک‌تری (یا تصویر رسید) ارسال کنید."
SUBMITTED = (
    "درخواست شما ثبت شد و در صف بررسی مدیر است.\nشماره پیگیری: {id}\nمبلغ اعلامی: {amount} تومان\n"
    "زمان بررسی ثابت نیست؛ به‌محض تصمیم‌گیری، نتیجه برای شما ارسال می‌شود."
)
OPEN_REQUEST = (
    "درخواست شارژ شما در صف بررسی است.\nشماره پیگیری: {id}\nمبلغ اعلامی: {amount} تومان\n"
    "زمان ثبت: {time}\nبه‌محض تصمیم‌گیری، نتیجه برای شما ارسال می‌شود."
)
CANCEL_REQUEST = "لغو درخواست"
CANCEL_ASK = (
    "آیا درخواست شماره {id} لغو شود؟\n"
    "⚠️ اگر مبلغ را واریز کرده‌اید، لغو نکنید؛ با لغو، واریز شما بررسی نمی‌شود."
)
CANCEL_YES = "بله، لغو شود"
CANCEL_NO = "نه، منتظر می‌مانم"
CANCEL_KEPT = "درخواست شما همچنان در صف بررسی است."
CANCELLED_BY_CUSTOMER = "درخواست شارژ شماره {id} لغو شد. برای ثبت درخواست جدید، «💰 افزایش موجودی» را بزنید."
CUSTOMER_CANCEL_REASON = "لغو توسط مشتری"
ADMIN_CUSTOMER_CANCELLED = (
    "ℹ️ مشتری درخواست شارژ #{id} ({amount} تومان) را لغو کرد. "
    "کارت این درخواست دیگر قابل بررسی نیست."
)
ADMIN_STALE = (
    "⏰ {count} درخواست شارژ بیش از ۳ ساعت در انتظار بررسی است. "
    "قدیمی‌ترین: #{oldest_id}، {hours} ساعت پیش.\nبرای دیدن آن‌ها /pending را بفرستید."
)

APPROVED = (
    "✅ شارژ حساب شما تأیید شد.\nشماره پیگیری: {id}\nمبلغ واریزی: {amount} تومان"
    "{bonus_line}\nمبلغ افزوده‌شده به موجودی شما: {credited} تومان"
)
ADJUSTED = (
    "✅ درخواست شما با اصلاح مبلغ تأیید شد.\nشماره پیگیری: {id}\n"
    "مبلغ تأییدشده: {amount} تومان (مبلغ اعلامی شما: {submitted} تومان)"
    "{bonus_line}\nمبلغ افزوده‌شده به موجودی شما: {credited} تومان"
)
BONUS_LINE = "\nبونس: {bonus} تومان"  # only when there is one
REJECTED = "❌ درخواست شارژ شما با شماره پیگیری {id} تأیید نشد.{reason}\nدر صورت نیاز با پشتیبانی تماس بگیرید."
REJECT_REASON = "\nدلیل: {reason}"
CANCELLED = "فرایند شارژ لغو شد. برای شروع دوباره، «💰 افزایش موجودی» را انتخاب کنید."
EXPIRED = "مهلت این درخواست تمام شده است. لطفاً دوباره از ابتدا شروع کنید."
RECEIPT_DOWNLOAD_FAILED = (
    "دریافت فایل با مشکل روبه‌رو شد. لطفاً دوباره رسید را ارسال کنید."
)
NO_OPEN_TOPUP = (
    "درخواست شارژ بازی که منتظر رسید باشد ندارید.\n"
    "برای ثبت رسید، ابتدا «💰 افزایش موجودی» را بزنید و حساب مقصد و مبلغ را وارد کنید؛ سپس رسید را بفرستید.\n"
    "اگر پیش‌تر واریز کرده‌اید، رسید را برای پشتیبانی بفرستید."
)
# to the main admin, in Telegram HTML
ADMIN_CARD_FAILED = (
    "⚠️ درخواست شارژ #{id} ثبت شد اما کارت آن به ربات پرداخت نرسید.\n"
    "کاربر: {user_id}، مبلغ اعلامی: {amount} تومان\n"
    "لطفاً درخواست را از پنل وب بررسی کنید."
)


def support_link(admin_username) -> str:
    """Telegram HTML link to the admin, or nothing when no username is set."""
    if not admin_username:
        return ""
    username = html.escape(admin_username.lstrip("@"), quote=True)
    return f'<a href="https://t.me/{username}">{SUPPORT_LINK}</a>'


def no_open_topup(admin_username) -> str:
    return "\n\n".join(
        part
        for part in (html.escape(NO_OPEN_TOPUP), support_link(admin_username))
        if part
    )


def no_destination(admin_username) -> str:
    """No active destination: point the customer to a direct message with the admin (Telegram HTML)."""
    if not admin_username:
        return html.escape(NO_DESTINATION)
    username = html.escape(admin_username.lstrip("@"), quote=True)
    return f'{html.escape(NO_DESTINATION)}\n\n<a href="https://t.me/{username}">{SUPPORT_LINK}</a>'


def bonus_hint(account) -> str:
    """The account's bonus rule for the amount step, or nothing. The bonus needs an amount
    strictly above the threshold (calculate_bonus)."""
    if account.bonus_threshold is None or not account.bonus_percent:
        return ""
    if account.bonus_threshold == 0:
        return BONUS_HINT_ANY.format(percent=account.bonus_percent)
    return BONUS_HINT.format(
        threshold=f"{account.bonus_threshold:,}", percent=account.bonus_percent
    )


def amount_too_low(minimum, admin_username) -> str:
    """Telegram HTML: the support link needs it."""
    link = support_link(admin_username)
    return html.escape(AMOUNT_TOO_LOW.format(minimum=f"{minimum:,}")) + (
        f"\n\n{link}" if link else ""
    )


def destination_label(account) -> str:
    """Button label for a destination: bank name only, never the card number."""
    return account.bank_name or "مقصد"


def account_details(account) -> str:
    """Destination details as Telegram HTML. Numbers are <code> so a tap copies them."""
    owner = " ".join(
        part for part in (account.owner_name, account.owner_family) if part
    )
    lines = [f"<b>{ACCOUNT_INFO_TITLE}</b>"]
    if account.payment_notice:
        lines.append(html.escape(account.payment_notice))
    if account.bank_name:
        lines.append(f"🏦 بانک: <b>{html.escape(account.bank_name)}</b>")
    if owner:
        lines.append(f"👤 به نام: {html.escape(owner)}")
    if account.card_number:
        lines.append(f"💳 شماره کارت: <code>{html.escape(account.card_number)}</code>")
    if account.account_number:
        lines.append(
            f"🔢 شماره حساب: <code>{html.escape(account.account_number)}</code>"
        )
    if account.shaba:
        lines.append(f"🔗 شماره شبا: <code>{html.escape(account.shaba)}</code>")
    lines += ["", ACCOUNT_COPY_HINT]
    return "\n".join(lines)


# ---- admin: request card ----------------------------------------------------
ADMIN_CARD = (
    "🧾 درخواست شارژ #{id}\n👤 کاربر: {user}\n🏦 مقصد: {destination}\n"
    "💰 مبلغ اعلامی: {amount} تومان\n🎁 بونس روی مبلغ اعلامی: {bonus} تومان"
)
RECEIPT_CAPTION = "🧾 رسید درخواست #{id}"
DUPLICATE_RECEIPT = "⚠️ این رسید قبلاً در درخواست #{other_id} ثبت شده است."
REJECT_ASK = "دلیل رد درخواست #{id} را انتخاب کنید. تا انتخاب، درخواست رد نمی‌شود."
REJECT_PRESETS = [  # buttons carry the index, not the text
    "مبلغ واریزی با مبلغ اعلام‌شده مطابقت ندارد",
    "رسید خوانا یا معتبر نیست",
    "واریزی در حساب ما ثبت نشده است",
]
REJECT_WRITE = "✍️ نوشتن دلیل"
REJECT_NONE = "بدون دلیل"
REJECT_BACK = "↩️ بازگشت"
REJECT_PROMPT = "دلیل رد درخواست #{id} را بنویسید (حداکثر 300 نویسه). برای انصراف /cancel را بفرستید."
REJECT_EMPTY = "متن خالی است. دلیل را بنویسید یا /cancel را بفرستید."
REJECT_MAX = 300
ADJUST_PROMPT = "مبلغ نهایی تأیید را به تومان وارد کنید:"
PREVIEW = "مبلغ نهایی: {amount} تومان\nبونس: {bonus} تومان\nمبلغ قابل افزایش موجودی: {credited} تومان"
STATUS_LABELS = {
    "PAID": "تأیید شده",
    "CANCELED": "رد شده",
    "PENDING": "در انتظار بررسی",
}
ALREADY_PROCESSED = "این درخواست قبلاً بررسی شده و وضعیت آن «{status}» است."
CARD_APPROVED = "✅ تأیید شد"
CARD_ADJUSTED = "✅ با اصلاح مبلغ تأیید شد"
CARD_REJECTED = "❌ رد شد"
NOT_ADMIN = "شما دسترسی مدیریت ندارید."
NOT_OWNER = "فقط مالک می‌تواند حساب‌های پرداخت را تغییر دهد."
NOT_FOUND = "درخواست پیدا نشد."
PENDING_LIST = "درخواست‌های در انتظار بررسی: {count}"
NO_PENDING = "هیچ درخواست در انتظار بررسی وجود ندارد."


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


# ---- admin: payment accounts ------------------------------------------------
MENU_TITLE = "پنل مدیریت شارژ"
MENU_HELP = "📖 راهنمای دستورات"
START_WELCOME = "👋 به ربات مدیریت پرداخت خوش آمدید.\nدرخواست‌های شارژ جدید همراه با رسید در اینجا ارسال می‌شوند."
# (command, description) for the payment bot's Telegram command menu and /help.
ADMIN_COMMANDS = [
    ("start", "شروع و نمایش منو"),
    ("admin", "پنل مدیریت شارژ"),
    ("pending", "درخواست‌های در انتظار"),
    ("help", "راهنمای دستورات"),
    ("cancel", "لغو عملیات جاری"),
]
PUBLIC_COMMANDS = [("start", "شروع"), ("help", "راهنما")]
HELP_TITLE = "📖 دستورات ربات پرداخت:"
MENU_PENDING = "درخواست‌های در انتظار ({count})"
MENU_ACCOUNTS = "حساب‌های پرداخت"
ACCOUNTS_TITLE = "حساب‌های پرداخت:"
ACCOUNT_BONUS_ON = "✅ {bank} · بونس {percent}٪ بالای {threshold} تومان"
ACCOUNT_BONUS_OFF = "⛔ {bank} · بدون بونس"
ACCOUNT_DETAIL = "🏦 {bank}\nشماره حساب: ...{tail}\nوضعیت: {status}\nآستانه بونس: {threshold}\nدرصد بونس: {percent}"
STATUS_ON = "فعال ✅"
STATUS_OFF = "غیرفعال ⛔"
NO_THRESHOLD = "بدون آستانه"
NO_BONUS = "بدون بونس"
EDIT_THRESHOLD_PROMPT = (
    "آستانه جدید را به تومان وارد کنید (عدد صفر یا بیشتر، یا «-» برای حذف آستانه):"
)
EDIT_PERCENT_PROMPT = "درصد جدید بونس را وارد کنید (عددی صحیح از 0 تا 100):"
EDIT_BAD = "ورودی معتبر نیست. دوباره وارد کنید یا با /cancel لغو کنید."
EDIT_SAVED = "تغییرات ذخیره شد."
EDIT_CANCELLED = "عملیات لغو شد."
ACCOUNT_NOT_FOUND = "حساب پیدا نشد."
