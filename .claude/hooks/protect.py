"""PreToolUse hook: block edits to secrets, lockfiles and committed Alembic revisions."""

import json
import os
import subprocess
import sys

data = json.load(sys.stdin)
path = data.get("tool_input", {}).get("file_path", "")
if not path:
    sys.exit(0)

root = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
rel = os.path.relpath(os.path.abspath(path), root).replace("\\", "/")
name = os.path.basename(rel)

reason = None
if name in (".env", "compose.env") or (name.startswith(".env.") and name != ".env.example"):
    reason = "secrets file"
elif rel == "panel/yarn.lock":
    reason = "lockfile; change package.json and run yarn instead"
elif rel.startswith("src/migration/alembic/versions/") and rel.endswith(".py"):
    tracked = subprocess.run(
        ["git", "ls-files", "--error-unmatch", rel], cwd=root, capture_output=True
    )
    if tracked.returncode == 0:
        reason = "committed Alembic revision; add a new revision instead"

if reason:
    print(f"Blocked edit to {rel}: {reason}.", file=sys.stderr)
    sys.exit(2)
