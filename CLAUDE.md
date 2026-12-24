# EloraVPNManager

VPN account manager: FastAPI backend (`src/`) + React admin panel (`panel/`), with a Telegram bot and x-ui server integration.

## Versions that matter (pinned old — don't write newer APIs)

- Python **3.9** (CI and `.venv`). No `match`, no `X | Y` type unions at runtime.
- FastAPI **0.125** (last line that supports Pydantic v1), **Pydantic v1** (`.dict()`, `class Config`, `orm_mode` — not `model_dump`/`ConfigDict`).
- SQLAlchemy 2.0, Alembic, PostgreSQL in prod (SQLite default in `src/db_config.py`).
- Panel: React 18, CRA (`react-scripts`), MUI **5**, Formik + Yup, Redux, react-router 6.22. Uses **yarn**.

## Commands

```bash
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
# panel (run inside panel/)
yarn test --watchAll=false
CI=true yarn build   # CI=true turns ESLint warnings into build errors
```

## Layout

- `src/<feature>/` — each feature has `models.py`, `schemas.py`, `service.py`, `router.py`; routers are wired in `src/__init__.py`.
- Money paths: `src/commerce` (orders, payments, transactions), `src/topup` (receipt top-up flow + bonus), `src/club`.
- Auth: `src/admins` (JWT). x-ui panel client: `src/middleware/x_ui.py`. Scheduled jobs: `src/jobs`.
- Tests use in-memory SQLite with only the needed tables (`tests/topup_db.py`): the shared metadata has a PostgreSQL JSONB column SQLite can't create, so never `Base.metadata.create_all()` without `tables=`.

## Rules

- Help is part of the feature. When you change what an operator or customer sees or does, update its page in `docs/help/en` **and** `docs/help/fa` in the same pull request. New feature: add a page and a manifest entry. Read `docs/help/CONTRIBUTING.md` first.
- Run `python scripts/check_help.py --base origin/main` before pushing. Only when nothing visible changes, add the commit trailer `Help-Not-Needed: <reason>`. Never add to `pending` or `excluded` to make the check pass.
- Never edit `.env` files or already-committed Alembic revisions; add a new revision instead.
- Changes to money, auth or Telegram handlers get a security review (`backend-design:security-reviewer`).
