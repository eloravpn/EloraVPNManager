"""Checks docs/help: both languages, links, and that every feature has a page.

python scripts/check_help.py                      the help files alone
python scripts/check_help.py --base origin/main   also what this branch changed
"""

import argparse
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HELP = "docs/help"
MANIFEST = HELP + "/manifest.json"
LANGUAGES = ("en", "fa")
# the words the panel shows for these are in panel/src/pages/help/index.js
TYPES = {
    "operators": ("getting-started", "how-to", "reference", "concepts"),
    "customers": ("guide",),
}
SOURCES = ("src/", "panel/src/pages/", "install.sh", "panel/src/layout/MenuConfig.js")

CODE = re.compile(r"^ *(```|~~~).*?^ *\1|`[^`\n]+`", re.M | re.S)
HEADING = re.compile(r"^(#{1,6}) ", re.M)
IMAGE = re.compile(r"!\[|<img", re.I)
LINK = re.compile(r"\]\(\s*([^)\s]*)")
EXTERNAL = re.compile(r"(https?|mailto|tg):", re.I)
TRAILER = "help-not-needed:"
PLACEHOLDER = "<reason>"  # copied from our own message without filling it in


def _under(path: str, prefixes) -> bool:
    """A prefix is a folder ending in "/", or one exact file."""
    return any(path == p or (p.endswith("/") and path.startswith(p)) for p in prefixes)


def _needs_help(path: str) -> bool:
    return (
        _under(path, SOURCES)
        and path.endswith((".py", ".js", ".sh"))
        and not path.endswith(".test.js")
    )


def _paths(entries: List[dict]) -> List[str]:
    return [entry["path"] for entry in entries]


def _file(lang: str, page: str) -> str:
    return f"{HELP}/{lang}/{page}.md"


def _check_page(name: str, page: str, lang: str, text: str, pages) -> List[str]:
    problems = []
    if lang == "fa" and not (
        text.startswith('<div dir="rtl">\n\n') and text.rstrip().endswith("\n\n</div>")
    ):
        problems.append(
            f'{name}: must start with <div dir="rtl"> and end with </div>, '
            "with a blank line inside each"
        )
    prose = CODE.sub("", text)
    if IMAGE.search(prose):
        problems.append(f"{name}: images are not allowed in help")
        return problems
    for href in LINK.findall(prose):
        if EXTERNAL.match(href):
            continue
        target = posixpath.normpath(posixpath.join(posixpath.dirname(page), href))
        if "#" in href:
            problems.append(f"{name}: link to a page, not to a part of it: {href}")
        elif not target.endswith(".md") or target[:-3] not in pages:
            problems.append(f"{name}: broken link: {href}")
        elif page.startswith("customers/") and not target.startswith("customers/"):
            problems.append(
                f"{name}: a customer page cannot link to an operator page: {href}"
            )
    return problems


def check_tree(root: Path, files: List[str]) -> List[str]:
    """Problems in the help files and in the coverage of `files` (repo-relative)."""
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    pages = _paths(manifest["pages"])
    problems = []

    for entry in manifest["pages"]:
        audience = entry["path"].split("/")[0]
        title = entry.get("title") or {}
        if (
            entry.get("audience") != audience
            or entry.get("type") not in TYPES.get(audience, ())
            or not all((title.get(lang) or "").strip() for lang in LANGUAGES)
        ):
            problems.append(
                f"{entry['path']}: wrong audience, type or title in {MANIFEST}"
            )

    for page in pages:
        headings = []
        for lang in LANGUAGES:
            name = _file(lang, page)
            if not (root / name).is_file():
                problems.append(f"{name}: missing")
                continue
            text = (root / name).read_text(encoding="utf-8")
            problems += _check_page(name, page, lang, text, pages)
            headings.append(HEADING.findall(CODE.sub("", text)))
        if len(headings) == 2 and headings[0] != headings[1]:
            problems.append(f"{page}: heading levels differ between en and fa")

    known = {_file(lang, page) for lang in LANGUAGES for page in pages}
    for lang in LANGUAGES:
        for found in sorted((root / HELP / lang).rglob("*")):
            name = found.relative_to(root).as_posix()
            if found.is_file() and name not in known:
                problems.append(f"{name}: not in {MANIFEST}")

    for entry in manifest["excluded"]:
        if not entry.get("reason", "").strip():
            problems.append(f"{entry['path']}: excluded without a reason")

    prefixes = [p for page in manifest["pages"] for p in page["covers"]]
    prefixes += _paths(manifest["excluded"]) + _paths(manifest["pending"])
    for path in files:
        if _needs_help(path) and not _under(path, prefixes):
            problems.append(
                f"{path}: no help page covers it. Add a page, or add it to the "
                f"`covers` of the page that describes it, in {MANIFEST}"
            )
    return problems


def check_diff(
    changed: List[str], manifest: dict, base_manifest: Optional[dict], waived: bool
) -> List[str]:
    """Problems in what a branch changed. `waived` skips all but the pending rule."""
    problems = []
    if base_manifest is not None:
        before = _paths(base_manifest["pending"])
        problems += [
            f"{path}: `pending` may only shrink. Write the page instead"
            for path in _paths(manifest["pending"])
            if not _under(path, before)
        ]
    if waived:
        return problems

    # the base counts too: dropping a page or its `covers` is not a way around the check
    covers: Dict[str, List[str]] = {}
    for source in (manifest, base_manifest or {"pages": []}):
        for entry in source["pages"]:
            covers.setdefault(entry["path"], []).extend(entry["covers"])

    touched: Dict[str, List[str]] = {}
    for page in covers:
        langs = [lang for lang in LANGUAGES if _file(lang, page) in changed]
        if langs:
            touched[page] = langs
        if len(langs) == 1:
            other = "fa" if langs[0] == "en" else "en"
            problems.append(f"{_file(other, page)}: update it too, {langs[0]} changed")

    missing: Dict[Tuple[str, ...], List[str]] = {}
    for path in filter(_needs_help, changed):
        covering = tuple(
            page for page, prefixes in covers.items() if _under(path, prefixes)
        )
        if covering and not any(page in touched for page in covering):
            missing.setdefault(covering, []).append(path)
    for covering, paths in missing.items():
        problems.append(
            f"{', '.join(paths)}: changed without help. Update one of these pages in "
            f"en and fa: {', '.join(covering)}. If nothing visible changed, add "
            "`Help-Not-Needed: <reason>` to the last block of a commit message"
        )
    return problems


def parse_reasons(log: str) -> Tuple[List[str], bool]:
    """The reasons in the trailers, and whether one of them was empty."""
    found = [
        line[len(TRAILER) :].strip()
        for line in log.splitlines()
        if line.lower().startswith(TRAILER)
    ]
    empty = ("", PLACEHOLDER)
    return [r for r in found if r not in empty], any(r in empty for r in found)


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        check=True,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ).stdout


def _base_manifest(base: str) -> Optional[dict]:
    if not _git("ls-tree", "--full-tree", "--name-only", base, MANIFEST).strip():
        return None
    return json.loads(_git("show", f"{base}:{MANIFEST}"))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check the help files.")
    parser.add_argument("--base", help="compare with this branch, e.g. origin/main")
    base = parser.parse_args(argv).base

    root = Path(_git("rev-parse", "--show-toplevel").strip())
    listed = _git(
        "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"
    )
    problems = check_tree(
        root, [path for path in listed.splitlines() if (root / path).is_file()]
    )
    if base:
        reasons, empty = parse_reasons(
            _git(
                "log",
                "--format=%(trailers:key=Help-Not-Needed,unfold)",
                f"{base}..HEAD",
            )
        )
        for reason in reasons:
            print(f"Help not needed: {reason}")
        if empty:
            problems.append("Help-Not-Needed: the reason is empty")
        # a rename counts as a deletion and an addition
        changed = _git("diff", "--name-only", "--no-renames", f"{base}...HEAD")
        manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
        problems += check_diff(
            changed.splitlines(), manifest, _base_manifest(base), bool(reasons)
        )

    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Persian text on a Windows console
    sys.exit(main())
