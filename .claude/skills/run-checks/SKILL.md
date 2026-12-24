---
name: run-checks
description: Run the same checks CI runs (backend unittest, panel tests and CI build) before pushing.
disable-model-invocation: true
argument-hint: "[backend|panel] (default: both)"
---

Run the checks from `.github/workflows/ci.yml` locally. Scope: "$ARGUMENTS" (empty means both).

Backend (repo root, use `.venv` Python if present):
- `python scripts/check_help.py --base origin/main` (compares commits, so commit first)
- `python -m unittest discover -s tests -p "test_*.py"`

Panel (inside `panel/`; run `yarn install --frozen-lockfile` first if `node_modules` is missing):
- `yarn test --watchAll=false` with `CI=true`
- `yarn build` with `CI=true` (ESLint warnings fail the build)

Run backend and panel in parallel where possible. Report pass/fail per step; for failures show the failing test or lint line with `file:line` and the likely cause. Don't fix anything unless asked.
