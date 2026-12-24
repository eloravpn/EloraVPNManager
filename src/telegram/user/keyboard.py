from typing import Optional
from urllib.parse import urlsplit

from telebot import types  # noqa

from src import config
from src.accounts.models import Account
from src.telegram import utils
from src.telegram.user import captions, discount_messages, messages


def _usable(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and not any(char.isspace() for char in url)
    )


class BotUserKeyboard:
    @staticmethod
    def main_menu():
        keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True)

        keyboard.add(
            types.InlineKeyboardButton(text=captions.MY_SERVICES),
            types.InlineKeyboardButton(text=captions.GET_TEST_SERVICE),
        )

        keyboard.add(
            types.InlineKeyboardButton(text=captions.BUY_OR_RECHARGE_SERVICE),
            types.InlineKeyboardButton(text=captions.PAYMENT),
        )
        keyboard.add(
            types.InlineKeyboardButton(text=captions.MY_PROFILE),
            types.InlineKeyboardButton(text=captions.PRICE_LIST),
        )

        keyboard.add(
            types.InlineKeyboardButton(text=captions.SUPPORT),
            types.InlineKeyboardButton(text=captions.HELP),
        )
        return keyboard

    @staticmethod
    def channel_menu():
        keyboard = types.InlineKeyboardMarkup(row_width=1)

        keyboard.add(
            types.InlineKeyboardButton(
                text=captions.CHANNEL, url=f"{config.TELEGRAM_CHANNEL_URL}"
            ),
            types.InlineKeyboardButton(
                text=captions.I_HAVE_SUBSCRIBED, callback_data="main_menu:"
            ),
        )

        return keyboard

    @staticmethod
    def help_links() -> Optional[types.InlineKeyboardMarkup]:
        """None when no address is usable: Telegram rejects a message with a bad URL."""
        keyboard = types.InlineKeyboardMarkup()
        for row in (
            (
                ("آیفون", config.IPHONE_HELP_POST_URL),
                ("اندروید", config.ANDROID_HELP_POST_URL),
            ),
            (
                ("ویندوز", config.WINDOWS_HELP_POST_URL),
                ("مک", config.MAC_HELP_POST_URL),
            ),
            ((captions.FULL_GUIDE, config.CUSTOMER_GUIDE_URL),),
        ):
            links = [(text, (url or "").strip()) for text, url in row]
            buttons = [
                types.InlineKeyboardButton(text=text, url=url)
                for text, url in links
                if _usable(url)
            ]
            if buttons:
                keyboard.add(*buttons)
        return keyboard if keyboard.keyboard else None

    @staticmethod
    def my_accounts(accounts):
        keyboard = types.InlineKeyboardMarkup()

        for account in accounts:

            service_name = utils.service_detail(account)

            keyboard.add(
                types.InlineKeyboardButton(
                    text=service_name,
                    callback_data=f"account_detail:{account.id}",
                )
            )

        return keyboard

    @staticmethod
    def history_button():
        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(
            types.InlineKeyboardButton(
                text=captions.HISTORY, callback_data="history:tx"
            )
        )
        return keyboard

    @staticmethod
    def buy_new_or_back():
        keyboard = types.InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            types.InlineKeyboardButton(
                text=discount_messages.BTN_BUY, callback_data="buy_service:"
            ),
            types.InlineKeyboardButton(
                text=captions.RETURN, callback_data="buy_or_recharge_service:"
            ),
        )
        return keyboard

    @staticmethod
    def select_account_to_recharge(accounts):
        """`accounts` are the ones that can be renewed: the caller has already checked."""
        keyboard = types.InlineKeyboardMarkup()

        keyboard.add(
            types.InlineKeyboardButton(
                text=captions.RETURN,
                callback_data=f"buy_or_recharge_service:",
            )
        )

        for account in accounts:
            service_name = utils.service_detail(account)
            keyboard.add(
                types.InlineKeyboardButton(
                    text=service_name,
                    callback_data=f"recharge_service_1:{account.id}",
                )
            )

        return keyboard

    @staticmethod
    def buy_or_recharge_services(available_services, account_id: int = 0):
        keyboard = types.InlineKeyboardMarkup(row_width=1)

        keyboard.add(
            types.InlineKeyboardButton(
                text=captions.BUY_NEW_SERVICE,
                callback_data=f"buy_service",
            )
        )

        keyboard.add(
            types.InlineKeyboardButton(
                text=captions.RECHARGE_SERVICE,
                callback_data=f"recharge_service",
            )
        )

        return keyboard

    @staticmethod
    def available_services(available_services, account_id: int = 0):
        keyboard = types.InlineKeyboardMarkup(row_width=1)

        keyboard.add(
            types.InlineKeyboardButton(
                text=captions.RETURN,
                callback_data=f"buy_or_recharge_service:",
            )
        )

        for available_service in available_services:
            discount = ""
            if available_service.discount_percent > 0:
                discount = f"({available_service.discount_percent}%)"

            price_readable_plain = ""
            if available_service.price_readable_plain:
                price_readable_plain = (
                    " " + available_service.price_readable_plain + " تومان "
                )

            name = available_service.name + price_readable_plain + discount

            keyboard.add(
                types.InlineKeyboardButton(
                    text=name,
                    callback_data=f"buy_service_step_1:{available_service.id}:{account_id}",
                )
            )

        return keyboard

    @staticmethod
    def my_account(account: Account, has_reserved_service: bool = False):
        keyboard = types.InlineKeyboardMarkup()

        keyboard.add(
            types.InlineKeyboardButton(
                text="🔳 دریافت کد QR", callback_data=f"qrcode:{account.id}"
            ),
            types.InlineKeyboardButton(
                text="🔄 به‌روزرسانی مصرف",
                callback_data=f"account_detail:{account.id}",
            ),
        )

        if not account.is_test and not has_reserved_service:
            keyboard.add(
                types.InlineKeyboardButton(
                    text="🛍 تمدید یا رزرو بسته",
                    callback_data=f"recharge_service_1:{account.id}",
                )
            )

        if has_reserved_service:
            keyboard.add(
                types.InlineKeyboardButton(
                    text=messages.BTN_CANCEL_RESERVE,
                    callback_data=f"cancel_reserve:{account.id}",
                )
            )

        if account.enable:
            keyboard.add(
                types.InlineKeyboardButton(
                    text=messages.BTN_REPLACE_LINK,
                    callback_data=f"replace_link:{account.id}",
                )
            )

        keyboard.add(
            types.InlineKeyboardButton(
                text="✏️ تغییر نام سرویس",
                callback_data=f"change_service_name:{account.id}",
            ),
            types.InlineKeyboardButton(
                text=captions.RETURN, callback_data=f"my_services:"
            ),
        )

        return keyboard

    @staticmethod
    def replace_link_confirm(account_id: int, uuid_prefix: str):
        # the first characters of the link shown: a second tap finds them changed
        keyboard = types.InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            types.InlineKeyboardButton(
                text=messages.BTN_REPLACE_LINK_YES,
                callback_data=f"replace_link_ok:{account_id}:{uuid_prefix}",
            ),
            types.InlineKeyboardButton(
                text=captions.RETURN, callback_data=f"account_detail:{account_id}"
            ),
        )
        return keyboard

    @staticmethod
    def cancel_reserve_confirm(account_id: int, order_id: int):
        # both ids are checked again at the confirmation; 64 bytes is the limit
        keyboard = types.InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            types.InlineKeyboardButton(
                text=messages.BTN_CANCEL_RESERVE_YES,
                callback_data=f"cancel_reserve_ok:{account_id}:{order_id}",
            ),
            types.InlineKeyboardButton(
                text=captions.RETURN, callback_data=f"account_detail:{account_id}"
            ),
        )
        return keyboard

    @staticmethod
    def buy_service_step_1(
        service_id: int,
        account_id: int = 0,
        payable: Optional[int] = None,
        show_code: bool = False,
        has_code: bool = False,
        join_channel: Optional[str] = None,
        topup: Optional[str] = None,
    ):
        keyboard = types.InlineKeyboardMarkup()

        # the amount on the button is what the customer saw: create_order refuses a higher one
        confirm = f"buy_service_step_2:{service_id}:{account_id}"
        if payable is not None:
            confirm += f":{payable}"
        cancel = types.InlineKeyboardButton(
            text="❌ انصراف", callback_data=f"main_menu:"
        )
        if topup:  # the balance is too low: a confirm button could only be refused
            keyboard.add(
                cancel,
                types.InlineKeyboardButton(
                    text=discount_messages.BTN_TOPUP, callback_data=topup
                ),
            )
        else:
            keyboard.add(
                cancel,
                types.InlineKeyboardButton(text="✅ تأیید خرید", callback_data=confirm),
            )
        if join_channel:
            keyboard.add(
                types.InlineKeyboardButton(
                    text=discount_messages.BTN_JOIN,
                    url=f"https://t.me/{join_channel}",
                )
            )
        if show_code:
            kind, text = (
                ("remove", discount_messages.BTN_REMOVE_CODE)
                if has_code
                else ("enter", discount_messages.BTN_HAVE_CODE)
            )
            keyboard.add(
                types.InlineKeyboardButton(
                    text=text, callback_data=f"dc:{kind}:{service_id}:{account_id}"
                )
            )

        return keyboard

    @staticmethod
    def low_balance(service_id: int, account_id: int, topup: str):
        keyboard = types.InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            types.InlineKeyboardButton(
                text=discount_messages.BTN_TOPUP, callback_data=topup
            ),
            types.InlineKeyboardButton(
                text=discount_messages.BTN_BACK,
                callback_data=f"buy_service_step_1:{service_id}:{account_id}",
            ),
        )
        return keyboard

    @staticmethod
    def buy_service_step_2(data: str):
        keyboard = types.InlineKeyboardMarkup()

        keyboard.add(
            types.InlineKeyboardButton(
                text="💳 پرداخت آنلاین", callback_data=f"online_payment:"
            )
        )

        return keyboard
