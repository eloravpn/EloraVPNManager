---
name: run-checks
description: Run the same checks CI runs (help, formatting, backend tests, migrations, panel tests and build) before pushing.
disable-model-invocation: true
argument-hint: "[backend|migrations|panel] (default: all)"
---

Run the checks from `.github/workflows/ci.yml` locally. Scope: "$ARGUMENTS" (empty means all).

Backend (repo root, use `.venv` Python if present):
- `python scripts/check_help.py --base origin/main` (compares commits, so commit first)
- `python -m black --check src tests main.py`
- `python -m unittest discover -s tests -p "test_*.py"`

Migrations (only on a throwaway PostgreSQL server that you started for this; if there is none, report the step as not run):
- On an empty database: `alembic upgrade head`.
- On a second empty database: `alembic upgrade $(python scripts/previous_release_head.py)`, then `alembic upgrade head`.
- Each time, `alembic current` must end with `(head)`.
- Set `SQLALCHEMY_DATABASE_URL` for each command. Never use the address in `.env`: it may be real data.

Panel (inside `panel/`; run `yarn install --frozen-lockfile` first if `node_modules` is missing):
- `yarn test --watchAll=false` with `CI=true`
- `yarn build` with `CI=true` (ESLint warnings fail the build)

Run the groups in parallel where possible. Report pass/fail per step; for failures show the failing test or lint line with `file:line` and the likely cause. Don't fix anything unless asked.
