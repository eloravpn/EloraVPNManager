"""Prints the newest migration of the last release, for the upgrade test in CI.

python scripts/previous_release_head.py            the last release before this commit
python scripts/previous_release_head.py v1.27.3    that release
"""

import ast
import re
import subprocess
import sys
from typing import Dict, List

VERSIONS = "src/migration/alembic/versions"
RELEASE = re.compile(r"v(\d+)\.(\d+)\.(\d+)")


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8"
    ).stdout


def _assigned(source: str) -> Dict[str, object]:
    """The revision ids in a migration file, read without running it."""
    values = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        for target in targets:
            if getattr(target, "id", None) in ("revision", "down_revision"):
                values[target.id] = ast.literal_eval(node.value)
    return values


def head_from_sources(sources: Dict[str, str]) -> str:
    revisions, parents = set(), set()
    for source in sources.values():
        values = _assigned(source)
        if "revision" not in values:
            continue
        revisions.add(values["revision"])
        down = values.get("down_revision")
        parents.update([down] if isinstance(down, str) else down or [])
    heads = sorted(revisions - parents)
    if len(heads) != 1:
        raise ValueError(f"expected one head, found: {', '.join(heads) or 'none'}")
    return heads[0]


def last_release(tags: List[str], tags_here: List[str]) -> str:
    """The newest final release, without the one this commit is being released as."""
    found = [tag for tag in tags if RELEASE.fullmatch(tag) and tag not in tags_here]
    if not found:
        raise ValueError("no release tag found; the checkout needs full history")
    return max(found, key=lambda tag: tuple(map(int, RELEASE.fullmatch(tag).groups())))


def head_of(tag: str) -> str:
    names = _git("ls-tree", "--full-tree", "--name-only", f"{tag}:{VERSIONS}")
    return head_from_sources(
        {
            name: _git("show", f"{tag}:{VERSIONS}/{name}")
            for name in names.splitlines()
            if name.endswith(".py")
        }
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        release = sys.argv[1]
    else:
        release = last_release(
            _git("tag", "--merged", "HEAD").split(),
            _git("tag", "--points-at", "HEAD").split(),
        )
    print(f"last release: {release}", file=sys.stderr)
    print(head_of(release))
