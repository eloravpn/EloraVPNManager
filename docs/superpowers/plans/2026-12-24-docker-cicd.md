# Docker and full CI/CD Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every change is checked before merging, every release is one tested Docker image, and one approval deploys it with backup and automatic recovery.

**Architecture:** One image holds the backend and the built panel. Docker Compose runs it behind Caddy with PostgreSQL. GitHub Actions builds and tests the image from a tag, waits for approval, then runs the server's `elora update` over a restricted SSH key.

**Tech Stack:** Python 3.9, FastAPI, Alembic, React (CRA, yarn), Docker Compose v2, Caddy 2, PostgreSQL 17, GitHub Actions, GHCR, Bash.

**Spec:** `docs/superpowers/specs/2026-12-24-docker-cicd-design.md`

## Global Constraints

- Python 3.9 and Pydantic v1. No newer syntax or APIs.
- Never edit a committed Alembic revision or a `.env` file. Black skips `src/migration/alembic/versions/`.
- One app process only. Never run bots or scheduled jobs against copied live data.
- Only Caddy publishes ports. Elora listens on `8000`, inside the Docker network only.
- Image: `ghcr.io/eloravpn/eloravpnmanager`, `linux/amd64`, non-root user `10001`, deployed by digest.
- Server folder: `/opt/elora`. The old installation in `/opt/elora-vpn` and its database are never changed.
- Existing subscription links keep the same scheme, domain and port.
- Workflows declare minimum `permissions`. Third-party actions are pinned to a full commit SHA. Never use `pull_request_target`.
- Look up current Docker, Caddy and GitHub Actions syntax before writing their files.
- When PR 141 is merged: changes to what an operator sees update `docs/help/en` and `docs/help/fa`, and `python scripts/check_help.py --base origin/main` passes.
- Changing GitHub settings, pushing tags, and anything on the live server need the owner's go-ahead each time.

## Review Focus

1. The SSH connection drops during an update: the update finishes or recovers by itself. (Task 8)
2. The disk is nearly full: the update refuses before stopping anything. (Task 8)
3. The old installation served plain HTTP on its port: old links still answer over HTTP, not HTTPS. (Task 11)
4. `.env` contains `$`, quotes, spaces around `=`, or a multi-line value: Elora reads the same values as before. (Task 5)
5. `.env` has `DEBUG=true`, which makes the app listen on `127.0.0.1`: it is still reachable from Caddy. (Task 3)

## Files

| Path | Responsibility |
|---|---|
| `.github/workflows/ci.yml` | All checks; also callable by the release |
| `.github/workflows/release.yml` | Tag to image, draft release, approval, deploy, publish |
| `.github/dependabot.yml` | Weekly grouped updates |
| `Dockerfile`, `.dockerignore` | The image |
| `docker/entrypoint.sh`, `docker/wait_for_db.py` | Container commands: `serve`, `migrate`, `server-files` |
| `deploy/compose.yaml` | `caddy`, `elora`, `postgres` |
| `deploy/compose.https.yaml`, `deploy/compose.port.yaml` | Published ports: 80 and 443; the old port |
| `deploy/compose.dev.yaml` | PostgreSQL for local development |
| `deploy/Caddyfile` | Reverse proxy |
| `deploy/elora` | Server command |
| `deploy/elora-deploy` | The only command the deploy key can run |
| `deploy/tests/*.sh` | Image and update tests |
| `src/system/health.py` | Health check |

---

## Stage 0: Clear the way

### Task 0: Land the work in flight

- [ ] **Step 1:** Owner merges PR 141.
- [ ] **Step 2:** With the owner's go-ahead, push `claude/pensive-wiles-7221aa` (commit `3496420`, package upgrades), open a pull request and merge it once CI passes.
- [ ] **Step 3:** Start each stage below on a new branch from the updated `origin/main`. One pull request per stage.

---

## Stage 1: Checks

### Task 1: Readable requirements and consistent formatting

**Files:** Modify `requirements.txt`, `pyproject.toml`, files Black reports. Test: `tests/test_requirements_file.py`.

- [ ] **Step 1: Write the failing test**

```python
class RequirementsFileTest(unittest.TestCase):
    def test_is_plain_utf8(self):
        data = Path("requirements.txt").read_bytes()
        self.assertFalse(data.startswith((b"\xff\xfe", b"\xfe\xff", b"\xef\xbb\xbf")))
        self.assertIn("fastapi==", data.decode("utf-8"))
```

- [ ] **Step 2:** Run `python -m unittest tests.test_requirements_file`. Expected: FAIL.
- [ ] **Step 3:** Convert the file to UTF-8 without BOM, LF line endings, same pins. Run the test. Expected: PASS.
- [ ] **Step 4:** Commit: `build: store requirements.txt as UTF-8`.
- [ ] **Step 5:** In `pyproject.toml` set `target-version = ['py39']` and add `src/migration/alembic/versions` to `extend-exclude`. Run `python -m black src tests main.py`, then `python -m black --check src tests main.py`. Expected: no file would be reformatted, and `git diff --stat` shows nothing under `versions/`.
- [ ] **Step 6:** Run the backend tests. Expected: `OK`. Commit on its own: `style: format backend with black`.

### Task 2: Required checks in CI

**Files:** Modify `.github/workflows/ci.yml`. Create `.github/dependabot.yml`, `scripts/previous_release_head.py`. Test: `tests/test_previous_release_head.py`.

**Interfaces:** Produces job names `backend`, `panel`, `migrations`, `audit`; `ci.yml` also runs on `workflow_call`. `previous_release_head.py` prints the Alembic head revision contained in a git tag: `head_of(tag: str) -> str`.

- [ ] **Step 1: Write the failing test**

```python
class PreviousReleaseHeadTest(unittest.TestCase):
    def test_finds_the_only_revision_nothing_builds_on(self):
        sources = {"a.py": 'revision = "a1"\ndown_revision = None\n',
                   "b.py": 'revision = "b2"\ndown_revision = "a1"\n'}
        self.assertEqual(head_from_sources(sources), "b2")

    def test_a_merge_revision_has_two_parents(self):
        sources = {"a.py": 'revision = "a1"\ndown_revision = None\n',
                   "b.py": 'revision = "b2"\ndown_revision = "a1"\n',
                   "c.py": 'revision = "c3"\ndown_revision = "a1"\n',
                   "d.py": 'revision = "d4"\ndown_revision = ("b2", "c3")\n'}
        self.assertEqual(head_from_sources(sources), "d4")
```

- [ ] **Step 2:** Run it. Expected: FAIL, no such function.
- [ ] **Step 3:** Implement `head_from_sources(sources: Dict[str, str]) -> str` (parse with `ast`, never execute) and `head_of(tag)` using `git ls-tree` and `git show`. Run the test. Expected: PASS. `python scripts/previous_release_head.py v1.27.3` prints `b7d2f4a9c6e1`.
- [ ] **Step 4:** Add a Black step to `backend`: `python -m black --check src tests main.py`.
- [ ] **Step 5:** Add `migrations` with a `postgres:17` service: `alembic upgrade head` on an empty database; then on a second empty database, `alembic upgrade <head of the last tag>` followed by `alembic upgrade head`. `alembic current` must end with `(head)` both times. It needs full git history and a `SQLALCHEMY_DATABASE_URL`.
- [ ] **Step 6:** Add `audit` (`pip-audit`, `yarn audit`), written to the job summary, never failing the run. It is not a required check.
- [ ] **Step 7:** Pin every action to a commit SHA with the version in a comment. Set `permissions: contents: read`.
- [ ] **Step 8:** Add Dependabot for `pip`, `npm` in `/panel`, `github-actions`, and `docker`: weekly, grouped, ignoring major updates of `pydantic`, `react` and `@mui/*`.
- [ ] **Step 9:** Commit, push the branch, open the pull request. Expected: all jobs pass. On a temporary commit, add a revision whose `upgrade()` runs `SELECT 1/0`; expected: `migrations` fails. Remove that commit.
- [ ] **Step 10:** Update `CLAUDE.md`, `.claude/skills/run-checks/SKILL.md` and `docs/ROADMAP.md` (add this project; correct the released phases). Commit.
- [ ] **Step 11:** After merging, with the owner's go-ahead, add a GitHub ruleset for `main`: pull request required, zero approvals, required checks `backend`, `panel`, `migrations`, no force push, no deletion.

---

## Stage 2: Docker

### Task 3: Settings that Docker controls

**Files:** Modify `src/config.py`, `main.py`, `src/system/version_manager.py`, `panel/src/pages/settings/add_edit/Basic.js`, `SSL.js`. Test: `tests/test_docker_settings.py`, `panel/src/pages/settings/add_edit/dockerManaged.test.js`.

**Interfaces:** Produces `config.IN_DOCKER: bool` from the environment variable `ELORA_DOCKER`, and `server_settings(in_docker: bool, debug: bool) -> ServerSettings` in `src/config.py`, a `NamedTuple` of `host, port, certfile, keyfile`. `GET /api/version` gains `managed_by_docker: bool`.

- [ ] **Step 1: Write the failing tests**

```python
def test_docker_ignores_what_the_panel_saved(self):
    with patch("src.config.get_setting", return_value="9999"):
        s = config.server_settings(in_docker=True, debug=False)
    self.assertEqual((s.host, s.port, s.certfile, s.keyfile), ("0.0.0.0", 8000, None, None))

def test_debug_in_docker_is_still_reachable(self):
    self.assertEqual(config.server_settings(in_docker=True, debug=True).host, "0.0.0.0")

def test_debug_outside_docker_stays_local(self):
    self.assertEqual(config.server_settings(in_docker=False, debug=True).host, "127.0.0.1")
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. `main.py` uses `server_settings` instead of its own `DEBUG` rule. In Docker, `reload` is always off. Keep the existing `UVICORN_*` names, because migrations import them. Run the tests. Expected: PASS.
- [ ] **Step 4:** Panel test: with `managed_by_docker: true`, `Basic` shows no "Uvicorn host" or "Uvicorn port" field, shows "Port and address are managed by Docker.", and saving posts only `CUSTOM_BASE_URL` and `SUBSCRIPTION_BASE_URL`. `SSL` shows "HTTPS certificates are managed by Docker." and no Save button. With `false`, both are unchanged.
- [ ] **Step 5:** Run it, see it fail, implement, see it pass. The two hidden fields must also leave the validation schema, or Save never submits.
- [ ] **Step 6:** Update the help pages for these settings in both languages. Commit: `feat: let Docker manage address, port and HTTPS`.

### Task 4: Check mode and health

**Files:** Create `src/system/health.py`. Modify `src/config.py`, `src/__init__.py`, `src/telegram/__init__.py`, `src/system/router.py`. Test: `tests/test_check_mode.py`, `tests/test_health.py`.

**Interfaces:** Produces `config.CHECK_MODE: bool` from the environment variable `ELORA_CHECK_MODE` only, never from the database. `is_healthy(db: Session) -> bool`. `GET /api/health` returns `200 {"status": "ok"}` or `503 {"status": "error"}`.

- [ ] **Step 1: Write the failing tests**
  - Health: `ok` when `alembic_version` equals the head of the code; `error` when it differs; `error` when the query raises. The body never contains the revision or the error text.
  - Check mode: in a subprocess with `ELORA_CHECK_MODE=1` and fake bot tokens, start the app with `TestClient`; `scheduler.running` is `False`, `TeleBot.infinity_polling` (patched) is never called, and shutdown raises nothing.
  - Without check mode, the same setup starts the scheduler and calls polling twice.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Both `start_bot` functions and `scheduler.start()` return early in check mode; `scheduler.shutdown()` runs only if the scheduler is running. Read the head once with `ScriptDirectory`, using an absolute path to `alembic.ini`.
- [ ] **Step 4:** Run them, then the full backend suite. Expected: PASS.
- [ ] **Step 5:** This touches Telegram startup: run `backend-design:security-reviewer` on the diff and fix what it confirms. Commit: `feat: add health endpoint and check mode`.

### Task 5: The image and Compose files

**Files:** Create `Dockerfile`, `.dockerignore`, `docker/entrypoint.sh`, `docker/wait_for_db.py`, `deploy/compose.yaml`, `deploy/compose.https.yaml`, `deploy/compose.port.yaml`, `deploy/Caddyfile`, `deploy/compose.env.example`, `deploy/tests/smoke.sh`, `.gitattributes`. Modify `.github/workflows/ci.yml`.

**Interfaces:**
- Build arguments: `VERSION`, `BUILD_DATE`. They produce `version.py` with `__version__` and `__build_date__`.
- Container commands: `serve` (default), `migrate`, `server-files` (copies the server files from the image to `/out`).
- `compose.env` keys: `ELORA_IMAGE`, `ELORA_VERSION`, `ELORA_SITES`, `ELORA_PORT`, `POSTGRES_PASSWORD`.
- Volumes: `postgres_data`, `caddy_data`, `caddy_config`.
- `smoke.sh <image>` exits 0 only if every check passes.

- [ ] **Step 1: Write `smoke.sh` first.** It starts the stack in check mode under a unique project name, on a free port, with `ELORA_SITES=http://:<port>`, runs `migrate`, and asserts:
  - `/api/health` returns `{"status":"ok"}`; `/api/version` returns the `VERSION` it was built with; `/` returns the panel page; a file named in `asset-manifest.json` loads.
  - `/static/config.json` has a `BASE_URL` starting with `http://localhost:<port>/`.
  - `docker compose port elora 8000` prints no published port.
  - The process user is `10001`, and the image contains no `/app/.env`.
  - With a `.env` holding `SUDO_PASSWORD = "p$a'ss word"` and a three-line `AVAILABLE_SERVICES`, `decouple.config` inside the container returns the same values as on the host.
  - Restarting `postgres` and `elora` together ends healthy, and starting `elora` with no database exits with an error naming the database.
  - It always removes its containers and volumes on exit.
- [ ] **Step 2:** Run it. Expected: FAIL, no image.
- [ ] **Step 3:** Write the `Dockerfile`: a Node 18 stage builds the panel with `CI=true`; a Python 3.9 stage builds the packages; the final slim stage has the runtime `libpq`, the app, `static/`, `pyqrcode/`, `alembic.ini`, the server files, `ELORA_DOCKER=1`, and a health check that calls `/api/health` with Python.
- [ ] **Step 4:** `wait_for_db.py` retries `SELECT 1` for up to 60 seconds. It must not import `src`, because that starts the whole app and reads settings. `serve` and `migrate` run it first. `serve` uses `exec`, so the panel's restart button and `docker stop` reach the app.
- [ ] **Step 5:** Compose: `restart: unless-stopped`, `depends_on` with `service_healthy`, log rotation (`10m`, 5 files), Elora's `.env` mounted read-only at `/app/.env`, `SQLALCHEMY_DATABASE_URL` set in `environment`. The Caddyfile is one site block for `{$ELORA_SITES}` that proxies to `elora:8000`.
- [ ] **Step 6:** `.gitattributes`: `*.sh`, `deploy/elora`, `deploy/elora-deploy`, `Dockerfile` and `Caddyfile` use `eol=lf`. The owner works on Windows, and CRLF breaks them.
- [ ] **Step 7:** Build and run `smoke.sh`. Expected: exit 0.
- [ ] **Step 8:** Add an `image` job to CI: build, `smoke.sh`, `shellcheck` on all scripts, and an image vulnerability report that never fails. After the pull request passes, add `image` to the required checks with the owner's go-ahead. Commit.

### Task 6: Local development with Docker

**Files:** Create `deploy/compose.dev.yaml`, `docs/development.md`. Modify `CLAUDE.md`, `.claude/skills/create-migration/SKILL.md`, `.claude/skills/run-checks/SKILL.md`, `panel/README.md`.

- [ ] **Step 1:** `compose.dev.yaml` runs only PostgreSQL 17, published on `127.0.0.1:5433`, with fixed development credentials and its own volume.
- [ ] **Step 2:** Verify on a clean checkout, following only `docs/development.md`: start the database, `alembic upgrade head`, `python main.py`, `yarn start`, log in to the panel. Correct the document until it works as written.
- [ ] **Step 3:** The migration skill uses this database and refuses any other address unless the user confirms. Remove the old repository and the `admin` password from `panel/README.md`. Commit: `docs: develop with a Docker database`.

---

## Stage 3: Release and deploy

### Task 7: Server command: install, backup, restore

**Files:** Create `deploy/elora`, `deploy/tests/server_test.sh`.

**Interfaces:** Produces `elora install --domain <d> [--port <p>] [--http]`, `elora backup` (prints the backup's path), `elora restore <path>`, `elora status`, `elora logs`. Environment `ELORA_HOME`, default `/opt/elora`. A backup is a folder `backups/<UTC time>_<version>/` with `db.dump` (custom format) and the server files.

- [ ] **Step 1: Write the failing tests** in `server_test.sh`, run as root on a throwaway Linux machine (the CI runner, or Debian in WSL):
  - `install` twice: the second run refuses and changes nothing.
  - After `install`, `.env` is `0600` and owned by `10001`, `compose.env` is `0600` and owned by root, backups are `0700`, and the stack is healthy. `install` prints the admin password once.
  - Insert a user, `backup`, delete the user, `restore`: the user is back.
  - Eleven backups leave the newest ten.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement in Bash with `set -euo pipefail` and everything inside `main "$@"`, so the file can be replaced while it runs. Passwords and the JWT key come from `openssl rand -hex 32`. `.env` exists before the first migration. A lock file allows one command at a time.
- [ ] **Step 4:** Run the tests and `shellcheck`. Expected: PASS. Commit.

### Task 8: Update with automatic recovery

**Files:** Modify `deploy/elora`. Create `deploy/tests/update_test.sh`, `deploy/tests/fixtures/`.

**Interfaces:** Produces `elora update [<version> [<digest>]]`; without arguments it takes `latest`. Exit codes: `0` updated; `10` refused, nothing changed; `20` failed and recovered; `30` failed after opening, owner must decide.

- [ ] **Step 1: Write the failing tests.** Fixtures build three images on the current one: good, a migration that raises, and a health check that always fails. Before each test, insert a user with balance `12345`.

| Test | Expected |
|---|---|
| good version | exit 0; new version in `/api/version`; balance kept; bots and jobs on |
| broken migration | exit 20; old version serving; same migration revision; balance kept |
| never healthy | exit 20; same as above |
| fails after opening | exit 30; no restore; prints the exact `elora restore <path>` command |
| older version than the current one | exit 10 |
| free space under twice the database size plus 2 GB | exit 10; the app never stopped |
| wrong digest | exit 10 |
| the calling shell is killed during the migration | the update still ends in one of the results above |
| Caddy during steps 2 to 5 of the spec | port closed |

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement in the spec's order (section 6, Deploy). Run the work as a systemd unit with `systemd-run --wait --pipe`, so a dropped connection cannot stop it. New server files come from the new image, after the backup. Record the current step in `update.state`; if it exists at start, refuse and name the backup to restore. Restoring recreates the database before `pg_restore`.
- [ ] **Step 4:** Run the tests. Expected: PASS. Run them in CI when `deploy/`, `docker/` or `Dockerfile` changes. Commit.

### Task 9: Restricted deploy key

**Files:** Create `deploy/elora-deploy`. Test: `deploy/tests/deploy_key_test.sh`.

**Interfaces:** Accepts exactly `deploy vX.Y.Z sha256:<64 hex>` in `SSH_ORIGINAL_COMMAND`, then runs `sudo /opt/elora/elora update <version> <digest>` and returns its exit code. `elora install-deploy-key <public key file>` creates user `elora-deploy`, the `authorized_keys` line with `restrict,command="..."`, and a sudo rule for that command only.

- [ ] **Step 1: Write the failing tests.** Accepted: a valid command. Rejected with exit 64 and without calling `sudo`: empty, `bash`, `deploy latest`, `deploy v1.2.3`, `deploy v1.2.3 sha256:abc`, a valid command followed by `; id`, and one with a newline.
- [ ] **Step 2:** Run, see them fail, implement, see them pass.
- [ ] **Step 3:** The scripts `sudo` runs, and their folders, must be writable by root only. Add a test. Run `backend-design:security-reviewer` on `deploy/`. Commit.

### Task 10: Release workflow

**Files:** Rewrite `.github/workflows/release.yml`. Create `scripts/release_notes.py`, `.claude/skills/release/SKILL.md`, `docs/deployment/install.md`, `docs/deployment/update-and-roll-back.md`, `docs/deployment/backups.md`. Modify `CLAUDE.md`, `docs/development.md`. Create `AGENTS.md`. Test: `tests/test_release_notes.py`.

**Interfaces:** Consumes `ci.yml` through `workflow_call`, `smoke.sh`, and `deploy vX.Y.Z sha256:...`. Repository variable `DEPLOY_ENABLED`. Environment `production` with secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_KEY`, `DEPLOY_KNOWN_HOSTS`. `build_notes(subjects: List[str], version: str) -> str`.

- [ ] **Step 1:** Test `build_notes`: today's five groups by prefix, no empty groups, and a subject containing `$(id)`, backticks or `EOF` appears unchanged. Implement. It replaces the shell version and passes notes by file, so commit text never reaches a shell.
- [ ] **Step 2:** Write the workflow, triggered by tags `v*.*.*`:

| Job | Does | Permissions |
|---|---|---|
| `verify` | tag format is valid and its commit is on `main` | read |
| `checks` | calls `ci.yml` | read |
| `image` | builds once, pushes as `:vX.Y.Z`, outputs the digest | packages write |
| `test-image` | `smoke.sh` on that digest | packages read |
| `draft` | draft release with notes; attaches `elora-vpn-backend.zip` as its only file | contents write |
| `production` | environment `production`; if `DEPLOY_ENABLED` is `true`, deploys over SSH with the pinned host key | read |
| `publish` | makes the release public and moves `:latest` to the digest | contents and packages write |

`production` uses `concurrency: production` with `cancel-in-progress: false`. Its error message explains exit codes 10, 20 and 30.
- [ ] **Step 3:** Until stage 5, the zip has the same contents as today and its notes keep the `install.sh` commands.
- [ ] **Step 4:** With the owner's go-ahead: create `production` with the owner as reviewer, limited to `v*` tags; leave `DEPLOY_ENABLED` as `false`; push a pre-release tag from `main`, and make the container package public. `v1.28.0-rc.1` must be accepted by `verify` and published as a pre-release without moving `:latest`; pre-releases never deploy. Expected: the workflow waits for approval, no release is public before it, and `docker pull` by digest works without logging in.
- [ ] **Step 5:** Write the three deployment documents and test `install.md` on a clean Debian. The first command is `sudo docker run --rm --user 0 -v /opt/elora:/out ghcr.io/eloravpn/eloravpnmanager:latest server-files`.
- [ ] **Step 6:** The release skill checks that `main` is green, proposes the version, drafts "Before you update" from new migrations and settings, and asks before pushing the tag. It has `disable-model-invocation: true` and never approves a deployment.
- [ ] **Step 7:** `AGENTS.md` points to `CLAUDE.md` and repeats nothing. `CLAUDE.md` gains the cycle, "never publish Elora's port" and "never run bots or jobs against copied live data". Commit.

---

## Stage 4: Move the live server

### Task 11: Migration command and guide

**Files:** Modify `deploy/elora`. Create `deploy/tests/migrate_test.sh`, `docs/deployment/migrate-to-docker.md`, `docs/deployment/migrate-to-docker.fa.md`.

**Interfaces:** Produces `elora migrate check|rehearse|prepare-https|switch|go-back`, reading the old installation from `--from`, default `/opt/elora-vpn`.

- [ ] **Step 1: Write the failing tests** against a fake old installation: v1.27.3 from its release zip, PostgreSQL on the machine, a systemd unit, two users, one order.
  - `check` lists every `localhost` or `127.0.0.1` in `.env`, `config_settings` and `host`, and changes nothing.
  - `rehearse` leaves the old service running and no containers behind, starts no bot or job, and prints the duration.
  - `switch`: row counts of every table match right after the restore; `user`, `account`, `order`, `payment`, `transaction` and the sum of `user.balance` match after migrating; the old service is stopped and disabled.
  - A mismatch stops the switch and starts the old service again.
  - Old address `https://d:8080`: port 8080 serves HTTPS. Old address `http://d:8080`: port 8080 serves HTTP. The scheme and port come from the effective `SUBSCRIPTION_BASE_URL`, database first.
  - A changed `static/config.json` is carried over.
  - `go-back` starts the old service with its data unchanged, and warns that newer changes are lost.
- [ ] **Step 2:** Run, see them fail, implement, see them pass. The old database is only read, with `pg_dump --no-owner --no-acl` as `postgres`. `.env` is copied unchanged.
- [ ] **Step 3:** Write the guide in English and Persian with the seven steps of the spec's section 7, the certificate warning, and the link to the last tag that contains `install.sh`. The owner reads the Persian version before it merges.
- [ ] **Step 4:** Commit, merge, and release this version with `DEPLOY_ENABLED` still `false`, so the published image contains `migrate`.

### Task 12: The live move (the owner runs it)

- [ ] **Step 1:** `elora migrate check`. Resolve everything it reports.
- [ ] **Step 2:** `elora migrate rehearse`. Compare the figures and agree on a quiet time that fits the measured duration.
- [ ] **Step 3:** `elora migrate prepare-https`, unless the old version uses 80 or 443. Expected: `https://<domain>/` shows a valid certificate.
- [ ] **Step 4:** `elora migrate switch`. Then log in, open an existing subscription link on the old port, and send the bot a message. If anything is wrong, run `elora migrate go-back` at once.
- [ ] **Step 5:** Reboot the server. Expected: panel, bot and jobs return without help.
- [ ] **Step 6:** Run `elora install-deploy-key`, add the four secrets, set `DEPLOY_ENABLED` to `true`. Release a small version and approve it. Expected: the server updates with no other step.

---

## Stage 5: Remove the old way

### Task 13: Delete `install.sh` and finish the docs

Start only after Task 12 is confirmed by the owner.

**Files:** Delete `install.sh`. Modify `.github/workflows/release.yml`, `README.md`, `tests/test_migration_heads.py`, `docs/ROADMAP.md`. Test: `tests/test_no_legacy_install.py`.

- [ ] **Step 1: Write the failing test:** `install.sh` does not exist, and no tracked file mentions `install.sh`, `elora-vpn-backend.zip`, `systemctl restart elora-vpn` or `/opt/elora-vpn`, except `docs/deployment/migrate-to-docker*.md`, `docs/superpowers/`, `deploy/elora`, `deploy/tests/` and the test itself.
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Delete the script and the zip steps. Rewrite the README's installation part around `docs/deployment/`. Remove claims that are no longer true, including certbot, the supported-systems list and the log paths. Put "Coming from `install.sh`?" with the guide's link near the top.
- [ ] **Step 4:** Run the test and the full CI. Expected: PASS. The release notes of this version start with the link to the migration guide.
- [ ] **Step 5:** Mark the project done in `docs/ROADMAP.md`. After at least two weeks, the owner cleans up the old installation with the guide's step 7.
