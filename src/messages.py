from src.commerce.schemas import PaymentMethod

PAYMENT_PAID_DESCRIPTION = """
✳️ بابت پرداخت با شناسه <code>{id}</code> به روش {method}
"""

USER_BALANCE = """
💰 موجودی حساب: <code>{balance}</code> تومان
"""

ORDER_PAID_DESCRIPTION = """
✳️ بابت سفارش با شناسه <code>{id}</code>
"""

ORDER_CANCELED_REFUND_DESCRIPTION = """
↩️ بازگشت وجه سفارش با شناسه <code>{id}</code>
"""

ADJUSTMENT_DESCRIPTION = "✏️ اصلاح موجودی: {reason}"

BONUS_DESCRIPTION = "🎁 هدیه: {reason}"

PAYMENT_REVERSED_DESCRIPTION = """
↩️ لغو پرداخت با شناسه <code>{id}</code>
"""

PAYMENT_REVERSED_NOTIFICATION = """
❌ پرداخت با شناسه <code>{id}</code> لغو شد.
{change}
📝 دلیل: {reason}
💰 موجودی حساب: <code>{balance}</code> تومان
"""

PAYMENT_REVERSED_CHANGE = """
➖ برداشت از موجودی حساب: <code>{amount}</code> تومان
"""

ORDER_CANCELED_NOTIFICATION = """
❌ سفارش {title} با شناسه <code>{id}</code> لغو شد.
{refund}{reason}{code}
💰 موجودی حساب: <code>{balance}</code> تومان
"""

ORDER_CANCELED_REFUND_LINE = """
➕ بازگشت به موجودی حساب: <code>{amount}</code> تومان
"""

ORDER_CANCELED_REASON_LINE = """
📝 دلیل: {reason}
"""

ORDER_CANCELED_CODE_LINE = """
🎟 کد تخفیف <code>{code}</code> دوباره قابل استفاده است.
"""

ORDER_REFUNDED_NOTIFICATION = """
↩️ وجه سفارش {title} با شناسه <code>{id}</code> بازگردانده شد.

➕ بازگشت به موجودی حساب: <code>{amount}</code> تومان
{service}
📝 دلیل: {reason}
💰 موجودی حساب: <code>{balance}</code> تومان
"""

ORDER_REFUNDED_SERVICE_OFF = """
⛔️ سرویس شما با شناسه {email} غیرفعال شد.
"""

REFERRAL_BONUS_DESCRIPTION = """
🎁 هدیه دعوت از کاربر {full_name} برای پیوستن به جمع ما.

✳️ کافیه ما رو به دوستان بیشتری معرفی کنی تا هدیه های بیشتری دریافت کنی!
"""

REFERRAL_ORDER_BONUS_DESCRIPTION = """
🎁 هدیه شما: {percent} درصد از مبلغ خرید {full_name}

✳️ دوستان بیشتری دعوت کنید تا هدیه‌های بیشتری بگیرید!
"""

REFERRAL_INVITER_REWARD_DESCRIPTION = """
🎁 هدیه شما برای دعوت از {full_name}

✳️ دوستان بیشتری دعوت کنید تا هدیه‌های بیشتری بگیرید!
"""

REFERRAL_FRIEND_BONUS_DESCRIPTION = """
🎁 هدیه خوش‌آمدگویی شما برای ورود با دعوت {full_name}
"""

PAYMENT_METHODS = {
    PaymentMethod.money_order.value: "کارت به کارت",
    PaymentMethod.online.value: "آنلاین",
    PaymentMethod.cryptocurrencies.value: "ارز دیجیتال",
}

TRANSACTION_DEPOSIT_NOTIFICATION = """
➕ <code>{amount}</code> تومان به موجودی حساب شما اضافه شد.
{description}"""

TRANSACTION_WITHDRAW_NOTIFICATION = """
➖ برداشت از موجودی حساب: <code>{amount}</code> تومان
{description}"""

ORDER_PAID_NOTIFICATION = """
✅ سفارش {title} با شناسه <code>{id}</code> پرداخت شد.

➖ برداشت از موجودی حساب: <code>{amount}</code> تومان
💰 موجودی حساب: <code>{balance}</code> تومان
"""

ORDER_COMPLETE_NOTIFICATION = """
✅ سفارش {title} با شناسه <code>{id}</code> انجام شد.
"""

ORDER_COMPLETE_WITH_LINK_NOTIFICATION = """
✅ سفارش {title} با شناسه <code>{id}</code> انجام شد.

🔗 لینک اشتراک:
<code>{link}</code>

📅 تاریخ پایان: {expired_at}
"""

ORDER_COMPLETE_QR_BUTTON = "🔳 دریافت کد QR"
ORDER_COMPLETE_GUIDE_BUTTON = "📚 راهنمای اتصال"
ORDER_COMPLETE_DETAIL_BUTTON = "📋 جزئیات سرویس"
RENEW_SERVICE_BUTTON = "🛍 تمدید یا رزرو بسته"

EXTENDED_DATA = "{gb} گیگابایت حجم"
EXTENDED_DAYS = "{days} روز اعتبار"

USER_NOTIFICATION_ACCOUNT_EXTENDED = """
✅ به سرویس شما با شناسه {id}، {added} اضافه شد.

<a href="https://t.me/{admin_id}">💬 ارتباط با پشتیبانی</a>
"""

ORDER_WAITING_CAPACITY_NOTIFICATION = """
✅ سفارش {title} با شناسه <code>{id}</code> پرداخت شد.

⏳ در حال حاضر ظرفیت سرورها تکمیل است. سفارش شما در صف می‌ماند و به‌محض آزاد شدن ظرفیت، خودکار انجام می‌شود و نیازی به پرداخت دوباره نیست.

<a href="https://t.me/{admin_id}">💬 ارتباط با پشتیبانی</a>
"""

ORDER_WAITING_CAPACITY_ADMIN = """
⚠️ ظرفیت همه سرورهای سرویس {title} پر است و سفارش پرداخت‌شده <code>{id}</code> در انتظار ظرفیت مانده است.
"""

USER_NOTIFICATION_ACCOUNT_EXPIRED_RESERVE = """
⏳ مدت سرویس {service_title} شما با شناسه {id} به دلیل {due} به پایان رسید.

بسته رزرو شما در حال فعال‌سازی است و به‌زودی سرویس شما دوباره فعال می‌شود. نیازی به خرید دوباره نیست.
"""

EXPIRE_TIME_LAST_DAY_NOTIFICATION = """
⏰ کمتر از یک روز تا پایان اعتبار سرویس {service_title} شما با شناسه {account_email} باقی مانده است.

برای اینکه سرویس شما قطع نشود، می‌توانید از <b>🛍 خرید سرویس</b> یک بسته رزرو بخرید. اگر موجودی کافی ندارید، ابتدا از <b>💰 افزایش موجودی</b> حساب خود را شارژ کنید.
"""

REMOVAL_WARNING_NOTIFICATION = """
⚠️ سرویس {service_title} شما با شناسه {account_email} غیرفعال است و به‌زودی، حداقل یک روز دیگر، برای همیشه حذف می‌شود.

برای نگه داشتن سرویس، از <b>🛍 خرید سرویس</b> آن را تمدید کنید. اگر موجودی کافی ندارید، ابتدا از <b>💰 افزایش موجودی</b> حساب خود را شارژ کنید.
"""
