# Develop Elora on your computer

The database runs in Docker. The backend and the panel run directly, so they reload when you save a file.

You need Docker Desktop, Python 3.9, Node.js 18 and yarn 1.

**Never use real bot tokens or a copy of live data here.** Elora would answer real customers and change accounts on real servers.

## First time

1. Start the database. It listens on this computer only, on port 5433.

   ```bash
   docker compose -f deploy/compose.dev.yaml up -d --wait
   ```

2. Install the backend packages.

   ```bash
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   source .venv/bin/activate       # Linux and macOS
   pip install -r requirements.txt
   ```

   On Linux and macOS, `psycopg2` is compiled during the installation. It needs a C compiler and the PostgreSQL client headers (`libpq-dev` on Debian and Ubuntu).

3. Copy `.env.example` to `.env`, then set these lines in it:

   ```
   SUDO_PASSWORD = "choose-one"
   JWT_SECRET_KEY = "development-only-0123456789-0123456789"
   DEBUG = True
   SQLALCHEMY_DATABASE_URL="postgresql://elora:elora@localhost:5433/elora_dev"
   ```

   An empty password, or `admin`, turns the admin login off. Without a `JWT_SECRET_KEY`, every reload logs you out.

4. Create the tables.

   ```bash
   alembic upgrade head
   ```

5. Install the panel packages.

   ```bash
   cd panel
   yarn install --frozen-lockfile
   ```

## Every day

Use two terminals:

```bash
python main.py              # backend, http://localhost:8000
cd panel && yarn start      # panel, http://localhost:3000
```

Open `http://localhost:3000` and log in as `admin` with the password from `.env`. The panel expects the backend on port 8000.

After pulling new code, run `alembic upgrade head` again.

## Useful commands

| To | Run |
|---|---|
| Stop the database, keep its data | `docker compose -f deploy/compose.dev.yaml stop` |
| Delete the development data and start again | `docker compose -f deploy/compose.dev.yaml down --volumes` |
| Start without scheduled jobs and bots | set `ELORA_CHECK_MODE = 1` in `.env` |
| Build the image that servers run | `docker build -t elora:dev .` |
| Test that image with the whole stack (Linux, macOS or WSL) | `deploy/tests/smoke.sh elora:dev` |
| Test installing, backing up and restoring with it, as root on a throwaway Linux machine | `sudo deploy/tests/server_test.sh elora:dev` |
| Test updates and recovery with it, on the same kind of machine, with systemd | `sudo deploy/tests/update_test.sh elora:dev` |
| Test the deploy key; creates and removes the user `elora-deploy` | `sudo deploy/tests/deploy_key_test.sh` |

To run the same checks as GitHub before pushing, see [the checks](../.claude/skills/run-checks/SKILL.md).
