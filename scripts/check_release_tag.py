"""Refuses a release tag that is malformed or not newer than the published releases.

python scripts/check_release_tag.py v1.28.0 < published-tags.txt

Prints the newest release before it, or nothing for the first one.
"""

import re
import sys
from typing import List

NUMBER = r"(0|[1-9]\d*)"
TAG = re.compile(rf"v{NUMBER}\.{NUMBER}\.{NUMBER}(-rc\.{NUMBER})?")


def _numbers(tag: str) -> tuple:
    return tuple(map(int, TAG.fullmatch(tag).groups()[:3]))


def previous_release(tag: str, published: List[str]) -> str:
    if not TAG.fullmatch(tag):
        raise ValueError(f"{tag!r} is not a release tag: vX.Y.Z or vX.Y.Z-rc.N")
    finals = [name for name in published if TAG.fullmatch(name) and "-" not in name]
    if not finals:
        return ""
    newest = max(finals, key=_numbers)
    if _numbers(tag) <= _numbers(newest):
        raise ValueError(f"{tag} is not newer than the published release {newest}")
    return newest


if __name__ == "__main__":
    try:
        print(previous_release(sys.argv[1], sys.stdin.read().split()))
    except ValueError as error:
        sys.exit(f"Error: {error}")
