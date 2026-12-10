"""PostToolUse hook: format the edited file with Black (Python) or Prettier (panel)."""

import json
import os
import subprocess
import sys

data = json.load(sys.stdin)
path = data.get("tool_input", {}).get("file_path", "")
if not path or not os.path.isfile(path):
    sys.exit(0)

root = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
rel = os.path.relpath(os.path.abspath(path), root).replace("\\", "/")

if rel.endswith(".py") and not rel.startswith("src/migration/alembic/versions/"):
    py = next(
        (
            p
            for p in (
                os.path.join(root, ".venv", "Scripts", "python.exe"),
                os.path.join(root, ".venv", "bin", "python"),
            )
            if os.path.isfile(p)
        ),
        sys.executable,
    )
    subprocess.run([py, "-m", "black", "-q", path], cwd=root)
elif rel.startswith("panel/src/") and rel.endswith(
    (".js", ".jsx", ".ts", ".tsx", ".css", ".json")
):
    bin_dir = os.path.join(root, "panel", "node_modules", ".bin")
    prettier = os.path.join(bin_dir, "prettier.cmd" if os.name == "nt" else "prettier")
    if os.path.isfile(prettier):  # skip quietly until `yarn install` has run
        subprocess.run([prettier, "--write", path], cwd=os.path.join(root, "panel"))
