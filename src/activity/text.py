import unicodedata
from typing import List, Optional

# forms of the same letter that Persian and Arabic keyboards type differently
_SAME_LETTER = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه"})


def clean(value: Optional[str], limit: int) -> Optional[str]:
    """Text any database takes: no NUL, no half characters, not too long."""
    if value is None:
        return None
    text = str(value).replace("\x00", "")
    return text.encode("utf-8", "replace").decode("utf-8")[:limit]


def search_words(text: str) -> List[str]:
    """The words of a text, so that different ways to type them are equal."""
    letters = []
    for char in unicodedata.normalize("NFKD", text).lower().translate(_SAME_LETTER):
        if unicodedata.combining(char):
            continue
        digit = unicodedata.digit(char, None)
        if digit is not None:
            letters.append(str(digit))
        else:
            letters.append(char if char.isalnum() else " ")
    return "".join(letters).split()
