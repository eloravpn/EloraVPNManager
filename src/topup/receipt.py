from __future__ import annotations

from typing import Optional

MAX_RECEIPT_BYTES = 10 * 1024 * 1024
PDF_MAGIC = b"%PDF-"


def receipt_ref_from_message(message) -> Optional[str]:
    """Platform media ref for a receipt: largest photo, an image document or a PDF. Else None."""
    photo = getattr(message, "photo", None)
    if photo:
        return photo[-1].file_id  # Telegram lists photo sizes ascending
    document = getattr(message, "document", None)
    mime = (document.mime_type or "") if document is not None else ""
    if mime.startswith("image/") or mime == "application/pdf":
        return document.file_id
    return None


def declared_size(message) -> Optional[int]:
    """The size Telegram reports for the receipt, when it reports one."""
    photo = getattr(message, "photo", None)
    item = photo[-1] if photo else getattr(message, "document", None)
    return getattr(item, "file_size", None)


def declared_pdf(message) -> bool:
    document = getattr(message, "document", None)
    return document is not None and (document.mime_type or "") == "application/pdf"


def is_pdf(data: bytes) -> bool:
    return data.startswith(PDF_MAGIC)
