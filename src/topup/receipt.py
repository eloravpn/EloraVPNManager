from __future__ import annotations

from typing import Optional


def receipt_ref_from_message(message) -> Optional[str]:
    """Platform media ref for a receipt: largest photo, or an image document. Else None."""
    photo = getattr(message, "photo", None)
    if photo:
        return photo[-1].file_id  # Telegram lists photo sizes ascending
    document = getattr(message, "document", None)
    if document is not None and (document.mime_type or "").startswith("image/"):
        return document.file_id
    return None
