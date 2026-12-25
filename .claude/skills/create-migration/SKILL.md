---
name: create-migration
description: Create, review and round-trip test an Alembic migration for a model change.
disable-model-invocation: true
argument-hint: "<short message, e.g. add bonus_percent to payment_account>"
---

Create an Alembic migration for: $ARGUMENTS

1. Confirm the model change is already in `src/<feature>/models.py` and the model module is imported by `src/database.py` metadata (autogenerate only sees imported models).
2. Check the target DB. Use the development database: `docker compose -f deploy/compose.dev.yaml up -d --wait`, address `postgresql://elora:elora@localhost:5433/elora_dev`. Read `SQLALCHEMY_DATABASE_URL` from `.env` without printing it. If it is any other address, stop and ask the user before running Alembic.
3. Run `alembic current` then `alembic revision --autogenerate -m "$ARGUMENTS"`.
4. Read the generated file in `src/migration/alembic/versions/` and fix what autogenerate gets wrong:
   - drops of tables/columns it didn't recognise (renames show up as drop + add — rewrite as `alter_column`/`op.rename_table`)
   - new `nullable=False` columns on existing tables need a `server_default` or a backfill step
   - enum changes on PostgreSQL need explicit `ALTER TYPE`
   - `downgrade()` must actually reverse `upgrade()`
5. Run the `backend-design:review-migration` skill on the file.
6. Round-trip: `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head`. All three must succeed.
7. Run `python -m black` on the new file. Report the revision id and anything you changed by hand.
