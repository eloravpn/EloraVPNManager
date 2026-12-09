# Persian copy for the top-up bot. Customer and admin wording reviewed for native-level Persian.

# ---- customer ---------------------------------------------------------------
CHOOSE_DEST = "لطفاً حساب مقصد را برای واریز انتخاب کنید:"
NO_DESTINATION = "در حال حاضر حساب مقصدی برای واریز فعال نیست. لطفاً کمی بعد دوباره تلاش کنید."
ALREADY_OPEN = "شما یک درخواست شارژ در انتظار بررسی دارید. پس از بررسی، نتیجه برای شما ارسال می‌شود."
ACCOUNT_INFO_TITLE = "اطلاعات حساب مقصد:"
ASK_AMOUNT = "مبلغ واریزی را به تومان وارد کنید (فقط عدد، مثال: 500000):"
BAD_AMOUNT = "مبلغ واردشده معتبر نیست. لطفاً عددی صحیح و بزرگ‌تر از صفر به تومان وارد کنید."
ASK_RECEIPT = "لطفاً تصویر رسید پرداخت را ارسال کنید."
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


def destination_label(account) -> str:
    """Button label for a destination: bank name only, never the card number."""
    return account.bank_name or "مقصد"


def account_details(account) -> str:
    """Full destination details, shown after the customer picks an account. Empty fields are skipped."""
    owner = " ".join(part for part in (account.owner_name, account.owner_family) if part)
    rows = [
        ("", account.payment_notice),
        ("بانک", account.bank_name),
        ("به نام", owner),
        ("شماره کارت", account.card_number),
        ("شماره حساب", account.account_number),
        ("شماره شبا", account.shaba),
    ]
    lines = [ACCOUNT_INFO_TITLE]
    lines += [f"{label}: {value}" if label else value for label, value in rows if value]
    return "\n".join(lines)


# ---- admin: request card ----------------------------------------------------
ADMIN_CARD = ("🧾 درخواست شارژ #{id}\n👤 کاربر: {user}\n🏦 مقصد: {destination}\n"
              "💰 مبلغ اعلامی: {amount} تومان\n🎁 بونس روی مبلغ اعلامی: {bonus} تومان")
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
