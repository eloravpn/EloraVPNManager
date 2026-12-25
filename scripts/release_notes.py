"""Writes the notes of a release from its commits.

python scripts/release_notes.py v1.28.0 --since v1.27.3 > notes.md

An annotated tag's message becomes "Before you update". Commit text never reaches a
shell: it goes from Git to the file through this script.
"""

import argparse
import re
import subprocess
import sys
from typing import List

GROUPS = (
    ("✨ Features", r"feat(ure)?s?|add(s|ed)?|new"),
    ("🐛 Bug Fixes", r"fix(es|ed)?|bug|patch"),
    ("📈 Improvements", r"improve[sd]?|update[sd]?|enhance[sd]?|refactor(s|ed)?"),
    ("📚 Documentation", r"docs?"),
)
OTHER = "🔄 Other Changes"
SCRIPT = "https://raw.githubusercontent.com/NaderJafari/EloraVPNManager/main/install.sh"
TRY = """### Try this version

Not for a server with customers. In Docker:

```bash
sudo elora update {version}
```
"""
UPDATE = f"""### Install or update

In Docker:

```bash
sudo elora update
```

Installed with `install.sh`:

```bash
curl -fsSL {SCRIPT} | sudo bash -s -- --update
```

New server, without Docker:

```bash
curl -fsSL {SCRIPT} | sudo bash
```

With your own domain and port:

```bash
curl -fsSL {SCRIPT} | sudo bash -s -- \\
  --domain your-domain.com \\
  --port 8080
```
"""


def _group(subject: str) -> str:
    for name, words in GROUPS:
        if re.match(rf"({words})\b", subject, re.IGNORECASE):
            return name
    return OTHER


def build_notes(subjects: List[str], version: str, before_update: str = "") -> str:
    parts = [f"Release {version} of Elora VPN Manager"]
    if before_update.strip():
        parts += ["### Before you update", before_update.strip()]
    parts.append("### What's Changed")
    for name in [name for name, _ in GROUPS] + [OTHER]:
        lines = [f"* {subject}" for subject in subjects if _group(subject) == name]
        if lines:
            parts += [f"#### {name}", "\n".join(lines)]
    # the other commands install the last final release
    parts.append(TRY.format(version=version) if "-" in version else UPDATE)
    return "\n\n".join(parts)


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8"
    ).stdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--since", default="", help="the release before this one")
    args = parser.parse_args()
    tag = f"refs/tags/{args.version}"
    commits = f"refs/tags/{args.since}..{tag}" if args.since else tag
    subjects = _git("log", "--no-merges", "--format=%s (%h)", commits).splitlines()
    before = ""
    if _git("cat-file", "-t", tag).strip() == "tag":
        # a tag needs a first line of its own, so only what follows it counts
        before = _git("for-each-ref", "--format=%(contents:body)", tag)
    sys.stdout.reconfigure(encoding="utf-8")
    print(build_notes(subjects, args.version, before), end="")


if __name__ == "__main__":
    main()
