import re
import unicodedata
from typing import List, Optional

# forms of the same letter that Persian and Arabic keyboards type differently
_SAME_LETTER = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ه"})
# "200,000" is the word 200000, as it is typed in the search
_THOUSANDS = re.compile(r"(?<=\d)[,\u060c\u066c](?=\d{3}(?!\d))")


def clean(value: Optional[str], limit: int) -> Optional[str]:
    """Text any database takes: no NUL, no half characters, not too long."""
    if value is None:
        return None
    text = str(value).replace("\x00", "")
    return text.encode("utf-8", "replace").decode("utf-8")[:limit]


def search_words(text: str) -> List[str]:
    """The words of a text, so that different ways to type them are equal."""
    text = _THOUSANDS.sub("", unicodedata.normalize("NFKD", text))
    letters = []
    for char in text.lower().translate(_SAME_LETTER):
        if unicodedata.combining(char):
            continue
        digit = unicodedata.digit(char, None)
        if digit is not None:
            letters.append(str(digit))
        else:
            letters.append(char if char.isalnum() else " ")
    return "".join(letters).split()
