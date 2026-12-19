import html

# Persian copy for the top-up bot. Customer and admin wording reviewed for native-level Persian.

# ---- customer ---------------------------------------------------------------
CHOOSE_DEST = "لطفاً حساب مقصد را برای واریز انتخاب کنید:"
NO_DESTINATION = ("در حال حاضر حساب مقصدی برای واریز فعال نیست. "
                  "برای دریافت شماره کارت یا پرداخت به روش‌های جایگزین، به پشتیبانی پیام دهید.")
SUPPORT_LINK = "💬 ارتباط با پشتیبانی"
ALREADY_OPEN = "شما یک درخواست شارژ در انتظار بررسی دارید. پس از بررسی، نتیجه برای شما ارسال می‌شود."
ACCOUNT_INFO_TITLE = "اطلاعات حساب مقصد"
ACCOUNT_COPY_HINT = "برای کپی هر شماره، روی آن ضربه بزنید."
ASK_AMOUNT = "مبلغ واریزی را به تومان وارد کنید (فقط عدد، مثال: 500000):\nبرای لغو، «انصراف» را بفرستید."
BAD_AMOUNT = "مبلغ واردشده معتبر نیست. لطفاً عددی صحیح و بزرگ‌تر از صفر به تومان وارد کنید."
ASK_RECEIPT = "لطفاً تصویر رسید پرداخت را ارسال کنید.\nبرای لغو، «انصراف» را بفرستید."
BAD_RECEIPT = "فقط تصویر رسید پرداخت پذیرفته می‌شود. لطفاً تصویر رسید را ارسال کنید."
SUBMITTED = "درخواست شما ثبت شد و در انتظار بررسی مدیر است.\nشماره پیگیری: {id}\nمبلغ اعلامی: {amount} تومان"
APPROVED = ("✅ شارژ حساب شما تأیید شد.\nشماره پیگیری: {id}\nمبلغ واریزی: {amount} تومان\n"
            "بونس: {bonus} تومان\nمبلغ افزوده‌شده به موجودی شما: {credited} تومان")
ADJUSTED = ("✅ درخواست شما با اصلاح مبلغ تأیید شد.\nشماره پیگیری: {id}\n"
            "مبلغ تأییدشده: {amount} تومان (مبلغ اعلامی شما: {submitted} تومان)\n"
            "بونس: {bonus} تومان\nمبلغ افزوده‌شده به موجودی شما: {credited} تومان")
REJECTED = "❌ درخواست شارژ شما با شماره پیگیری {id} تأیید نشد.{reason}\nدر صورت نیاز با پشتیبانی تماس بگیرید."
REJECT_REASON = "\nدلیل: {reason}"
CANCELLED = "فرایند شارژ لغو شد. برای شروع دوباره، «💰 افزایش موجودی» را انتخاب کنید."
EXPIRED = "مهلت این درخواست تمام شده است. لطفاً دوباره از ابتدا شروع کنید."
RECEIPT_DOWNLOAD_FAILED = "دریافت تصویر با مشکل روبه‌رو شد. لطفاً دوباره تصویر رسید را ارسال کنید."
NO_OPEN_TOPUP = ("درخواست شارژ بازی که منتظر رسید باشد ندارید.\n"
                 "برای ثبت رسید، ابتدا «💰 افزایش موجودی» را بزنید و حساب مقصد و مبلغ را وارد کنید؛ سپس رسید را بفرستید.\n"
                 "اگر پیش‌تر واریز کرده‌اید، رسید را برای پشتیبانی بفرستید.")
# to the main admin, in Telegram HTML
ADMIN_CARD_FAILED = ("⚠️ درخواست شارژ #{id} ثبت شد اما کارت آن به ربات پرداخت نرسید.\n"
                     "کاربر: {user_id}، مبلغ اعلامی: {amount} تومان\n"
                     "لطفاً درخواست را از پنل وب بررسی کنید.")


def support_link(admin_username) -> str:
    """Telegram HTML link to the admin, or nothing when no username is set."""
    if not admin_username:
        return ""
    username = html.escape(admin_username.lstrip("@"), quote=True)
    return f'<a href="https://t.me/{username}">{SUPPORT_LINK}</a>'


def no_open_topup(admin_username) -> str:
    return "\n\n".join(part for part in (html.escape(NO_OPEN_TOPUP), support_link(admin_username)) if part)


def no_destination(admin_username) -> str:
    """No active destination: point the customer to a direct message with the admin (Telegram HTML)."""
    if not admin_username:
        return html.escape(NO_DESTINATION)
    username = html.escape(admin_username.lstrip("@"), quote=True)
    return f'{html.escape(NO_DESTINATION)}\n\n<a href="https://t.me/{username}">{SUPPORT_LINK}</a>'


def destination_label(account) -> str:
    """Button label for a destination: bank name only, never the card number."""
    return account.bank_name or "مقصد"


def account_details(account) -> str:
    """Destination details as Telegram HTML. Numbers are <code> so a tap copies them."""
    owner = " ".join(part for part in (account.owner_name, account.owner_family) if part)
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
        lines.append(f"🔢 شماره حساب: <code>{html.escape(account.account_number)}</code>")
    if account.shaba:
        lines.append(f"🔗 شماره شبا: <code>{html.escape(account.shaba)}</code>")
    lines += ["", ACCOUNT_COPY_HINT]
    return "\n".join(lines)


# ---- admin: request card ----------------------------------------------------
ADMIN_CARD = ("🧾 درخواست شارژ #{id}\n👤 کاربر: {user}\n🏦 مقصد: {destination}\n"
              "💰 مبلغ اعلامی: {amount} تومان\n🎁 بونس روی مبلغ اعلامی: {bonus} تومان")
RECEIPT_CAPTION = "🧾 رسید درخواست #{id}"
DUPLICATE_RECEIPT = "⚠️ این رسید قبلاً در درخواست #{other_id} ثبت شده است."
ADJUST_PROMPT = "مبلغ نهایی تأیید را به تومان وارد کنید:"
PREVIEW = "مبلغ نهایی: {amount} تومان\nبونس: {bonus} تومان\nمبلغ قابل افزایش موجودی: {credited} تومان"
STATUS_LABELS = {"PAID": "تأیید شده", "CANCELED": "رد شده", "PENDING": "در انتظار بررسی"}
ALREADY_PROCESSED = "این درخواست قبلاً بررسی شده و وضعیت آن «{status}» است."
CARD_APPROVED = "✅ تأیید شد"
CARD_ADJUSTED = "✅ با اصلاح مبلغ تأیید شد"
CARD_REJECTED = "❌ رد شد"
NOT_ADMIN = "شما دسترسی مدیریت ندارید."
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
EDIT_THRESHOLD_PROMPT = "آستانه جدید را به تومان وارد کنید (عدد صفر یا بیشتر، یا «-» برای حذف آستانه):"
EDIT_PERCENT_PROMPT = "درصد جدید بونس را وارد کنید (عددی صحیح از 0 تا 100):"
EDIT_BAD = "ورودی معتبر نیست. دوباره وارد کنید یا با /cancel لغو کنید."
EDIT_SAVED = "تغییرات ذخیره شد."
EDIT_CANCELLED = "عملیات لغو شد."
ACCOUNT_NOT_FOUND = "حساب پیدا نشد."
