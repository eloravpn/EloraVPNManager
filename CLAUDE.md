# EloraVPNManager

VPN account manager: FastAPI backend (`src/`) + React admin panel (`panel/`), with a Telegram bot and x-ui server integration.

## Versions that matter (pinned old — don't write newer APIs)

- Python **3.13** (image, CI and `.venv`). No `match`, no `X | Y` type unions at runtime.
- FastAPI **0.125** (last line that supports Pydantic v1), **Pydantic v1** (`.dict()`, `class Config`, `orm_mode` — not `model_dump`/`ConfigDict`).
- SQLAlchemy 2.0, Alembic, PostgreSQL 17 in Docker (SQLite default in `src/db_config.py`).
- Panel: React 18, CRA (`react-scripts`), MUI **5**, Formik + Yup, Redux, react-router 6.22. Uses **yarn**.

## Commands

Setting up a computer for development: `docs/development.md`.

```bash
# development database, localhost:5433
docker compose -f deploy/compose.dev.yaml up -d --wait
# backend tests (same as CI)
python -m unittest discover -s tests -p "test_*.py"
# help docs: both languages, links, and help for every changed feature (compares commits)
python scripts/check_help.py --base origin/main
# format backend (CI fails on unformatted code; committed Alembic revisions are excluded)
python -m black src tests main.py
# migrations (script_location = src/migration/alembic; DB url from SQLALCHEMY_DATABASE_URL)
alembic revision --autogenerate -m "msg"
alembic upgrade head
# newest migration of the last release: CI upgrades PostgreSQL from there and from empty
python scripts/previous_release_head.py
# image, and the whole stack from it (CI job `image`; Linux, macOS or WSL)
docker build -t elora:check . && deploy/tests/smoke.sh elora:check
# the server command, as root on a throwaway Linux machine or WSL (ports 80 and 443)
sudo deploy/tests/server_test.sh elora:check
sudo deploy/tests/update_test.sh elora:check   # needs systemd
sudo deploy/tests/deploy_key_test.sh           # creates the user elora-deploy
sudo OLD_PYTHON=python3.9 deploy/tests/migrate_test.sh elora:check # systemd and PostgreSQL; moves a real v1.27.3
deploy/tests/install_guide_test.sh elora:check # runs the commands of docs/deployment/install.md
# the release steps, with stand-ins for GitHub and SSH; the second needs Docker
scripts/tests/release_test.sh && scripts/tests/release_image_test.sh
# panel (run inside panel/)
yarn test --watchAll=false
CI=true yarn build   # CI=true turns ESLint warnings into build errors
```

## Layout

- `src/<feature>/` — each feature has `models.py`, `schemas.py`, `service.py`, `router.py`; routers are wired in `src/__init__.py`.
- Money paths: `src/commerce` (orders, payments, transactions), `src/topup` (receipt top-up flow + bonus), `src/club`.
- Auth: `src/admins` (JWT). x-ui panel client: `src/middleware/x_ui.py`. Scheduled jobs: `src/jobs`.
- Docker: `Dockerfile`, `docker/` (start-up inside the image), `deploy/` (Compose, Caddy, tests, `elora`, the command operators run on the server, with `migrate.sh` for its `migrate` command, and `elora-deploy`, the only command the deploy key can run). Files a server needs are copied into the image by name in the `Dockerfile`. A new top-level folder the app needs must also be listed in `.dockerignore` and copied in the `Dockerfile`.
- Release: a tag `vX.Y.Z` on `main` starts `.github/workflows/release.yml`; its steps are in `scripts/release.sh`. Guides for operators: `docs/deployment/`.
- `ELORA_CHECK_MODE=1` starts the app without jobs and bots. `GET /api/health` is public and must never say more than ok or error.
- Tests use in-memory SQLite with only the needed tables (`tests/topup_db.py`): the shared metadata has a PostgreSQL JSONB column SQLite can't create, so never `Base.metadata.create_all()` without `tables=`.

## From a change to production

Branch, pull request to `main`, required checks, merge, version tag, tested image and draft release, **the owner's approval**, server update, public release. Details: `docs/development.md`. Only the owner starts a release (`/release`), and agents never approve one, publish one by hand, or move a tag.

## Rules

- Never publish Elora's port (8000) or the database's in the Compose files. Elora trusts forwarded headers from anyone, so only Caddy may reach it.
- Never run bots or scheduled jobs against copied live data: they would message real customers and change real x-ui servers. Use `ELORA_CHECK_MODE=1`.
- Help is part of the feature. When you change what an operator or customer sees or does, update its page in `docs/help/en` **and** `docs/help/fa` in the same pull request. New feature: add a page and a manifest entry. Read `docs/help/CONTRIBUTING.md` first.
- Run `python scripts/check_help.py --base origin/main` before pushing. Only when nothing visible changes, add the commit trailer `Help-Not-Needed: <reason>`. Never add to `pending` or `excluded` to make the check pass.
- Never edit `.env` files or already-committed Alembic revisions; add a new revision instead.
- Changes to money, auth or Telegram handlers get a security review (`backend-design:security-reviewer`).
