from __future__ import annotations

from typing import List, NamedTuple, Optional, Protocol


class Button(NamedTuple):
    label: str  # Persian label
    token: str  # platform-neutral action, e.g. "tu:a:123" (under 64 bytes)


class Messenger(Protocol):
    def send_text(
        self, chat_id: int, text: str, buttons: Optional[List[List[Button]]] = None
    ) -> None: ...

    def send_photo(
        self,
        chat_id: int,
        photo_ref: str,
        caption: str,
        buttons: Optional[List[List[Button]]] = None,
    ) -> None: ...

    def send_document(
        self,
        chat_id: int,
        data: bytes,
        filename: str,
        caption: str,
        buttons: Optional[List[List[Button]]] = None,
    ) -> None:
        """Upload file bytes under a file name (the receipt bytes, e.g. a PDF)."""

    def send_html(self, chat_id: int, html_text: str) -> None:
        """Send formatted text (Telegram HTML subset)."""

    def edit_text(self, chat_id: int, message_id: int, text: str) -> None:
        """Replace a sent text message and remove its buttons."""

    def download_receipt(self, photo_ref: str) -> bytes: ...
