import html
from typing import Optional

from src.campaign.schemas import NAME_MAX, visible_length  # noqa: F401 (re-export)


def render_message(template: str, first_name: Optional[str]) -> str:
    """Fill {first_name} with the escaped, cut-down name.

    str.replace, not .format: messages may contain other braces.
    """
    name = html.escape((first_name or "")[:NAME_MAX])
    return template.replace("{first_name}", name)
