---
name: run-checks
description: Run the same checks CI runs (help, formatting, backend tests, migrations, panel tests and build, Docker image) before pushing.
disable-model-invocation: true
argument-hint: "[backend|migrations|panel|image] (default: all)"
---

Run the checks from `.github/workflows/ci.yml` locally. Scope: "$ARGUMENTS" (empty means all).

Backend (repo root, use `.venv` Python if present):
- `python scripts/check_help.py --base origin/main` (compares commits, so commit first)
- `python -m black --check src tests main.py`
- `python -m unittest discover -s tests -p "test_*.py"`

Migrations (only on a throwaway PostgreSQL server that you started for this; if there is none, report the step as not run). With Docker: `docker run --rm -d -p 127.0.0.1:5434:5432 -e POSTGRES_PASSWORD=ci postgres:17-bookworm`, and stop that container at the end:
- On an empty database: `alembic upgrade head`.
- On a second empty database: `alembic upgrade $(python scripts/previous_release_head.py)`, then `alembic upgrade head`.
- Each time, `alembic current` must end with `(head)`.
- Set `SQLALCHEMY_DATABASE_URL` for each command. Never use the address in `.env`: it may be real data.

Image (Linux, macOS or WSL, with Docker running; otherwise report it as not run):
- `docker build -t elora:check .`, then `deploy/tests/smoke.sh elora:check`
- After a change to `deploy/`: `sudo deploy/tests/server_test.sh elora:check`, `sudo deploy/tests/update_test.sh elora:check` and `sudo deploy/tests/deploy_key_test.sh`, on a throwaway Linux machine with systemd. The first uses ports 80 and 443. The last creates a user.
- After a change to `deploy/elora` or `deploy/migrate.sh`: `sudo OLD_PYTHON=<python 3.9> deploy/tests/migrate_test.sh elora:check`, on the same kind of machine with PostgreSQL installed. It moves a real v1.27.3 into Docker.
- After a change to the installation guide: `deploy/tests/install_guide_test.sh elora:check`
- `scripts/tests/release_image_test.sh`
- `shellcheck docker/*.sh deploy/*.sh deploy/elora deploy/elora-deploy deploy/tests/*.sh scripts/*.sh scripts/tests/*.sh`

The CI job `audit` only reports known vulnerabilities and never fails: nothing to run here.

Release steps (Bash; needs no Docker): `scripts/tests/release_test.sh`. After a change to `.github/workflows`: `actionlint`.

Panel (inside `panel/`; run `yarn install --frozen-lockfile` first if `node_modules` is missing):
- `yarn test --watchAll=false` with `CI=true`
- `yarn build` with `CI=true` (ESLint warnings fail the build)

Run the groups in parallel where possible. Report pass/fail per step; for failures show the failing test or lint line with `file:line` and the likely cause. Don't fix anything unless asked.
