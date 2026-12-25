import html

from src import telegram
from src.admins import directory
from src.admins.link import LinkChange
from src.logger import logger
from src.telegram import utils

LINKED = (
    "🔗 حساب تلگرام مدیر «{username}» در پنل وصل شد.\n"
    "اگر از این تغییر خبر ندارید، آن را در پنل بررسی کنید."
)
UNLINKED = (
    "🔗 اتصال حساب تلگرام مدیر «{username}» برداشته شد.\n"
    "اگر از این تغییر خبر ندارید، آن را در پنل بررسی کنید."
)


def link_changed(change: LinkChange) -> None:
    """Tell the old account, the new one and every linked owner.

    No preference switches this off: it is how a stolen link gets noticed.
    Never raises, because the change itself is already saved.
    """
    if telegram.bot is None or change.old_id == change.new_id:
        return
    text = UNLINKED if change.new_id is None else LINKED
    text = text.format(username=html.escape(change.username))
    try:
        owners = directory.linked_ids(owners_only=True)
    except Exception as error:
        logger.error(utils.safe_error_text(error))
        owners = []
    # a dict and not a set: each once, in this order
    for chat_id in dict.fromkeys([change.old_id, change.new_id, *owners]):
        if chat_id is None:
            continue
        try:
            telegram.bot.send_message(chat_id, text=text, parse_mode="html")
        except Exception as error:
            logger.error(utils.safe_error_text(error))
