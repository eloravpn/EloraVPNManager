# Develop Elora on your computer

The database runs in Docker. The backend and the panel run directly, so they reload when you save a file.

You need Docker Desktop, Python 3.13, Node.js 18 and yarn 1.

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

   Use Python 3.13 for this: `python --version` shows yours. If your `.venv` is from an older Python, delete it and create it again.

   On Linux and macOS, `psycopg2` is compiled during the installation. It needs a C compiler and the PostgreSQL client headers (`libpq-dev` on Debian and Ubuntu).

3. Copy `.env.example` to `.env`, then set these lines in it:

   ```
   SUDO_PASSWORD = "choose-one"
   JWT_SECRET_KEY = "development-only-0123456789-0123456789"
   DEBUG = True
   SQLALCHEMY_DATABASE_URL="postgresql://elora:elora@localhost:5433/elora_dev"
   ```

   These create the first owner at the first start. With an empty password, or `admin`, nobody is created and nobody can log in. Without a `JWT_SECRET_KEY`, every reload logs you out.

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

Changing the password in `.env` later does nothing. If you forgot the one you set in the panel, run `python -m src.admins.reset_owner admin`: it prints a new temporary password.

After pulling new code, run `alembic upgrade head` again.

## Useful commands

| To | Run |
|---|---|
| Stop the database, keep its data | `docker compose -f deploy/compose.dev.yaml stop` |
| Delete the development data and start again | `docker compose -f deploy/compose.dev.yaml down --volumes` |
| Start without scheduled jobs and bots | set `ELORA_CHECK_MODE = 1` in `.env`. The Docker stack ignores it there: set `ELORA_CHECK_MODE=1` in its `compose.env` |
| Build the image that servers run | `docker build -t elora:dev .` |
| Test that image with the whole stack (Linux, macOS or WSL) | `deploy/tests/smoke.sh elora:dev` |
| Test installing, backing up and restoring with it, as root on a throwaway Linux machine | `sudo deploy/tests/server_test.sh elora:dev` |
| Test updates and recovery with it, on the same kind of machine, with systemd | `sudo deploy/tests/update_test.sh elora:dev` |
| Test moving a server that was installed with `install.sh`, with PostgreSQL too | `sudo OLD_PYTHON=python3.9 deploy/tests/migrate_test.sh elora:dev` |
| Run either of the tests that need ports 80 and 443 as GitHub does, in a privileged container with systemd, PostgreSQL and ports of its own | `deploy/tests/in_box.sh elora:dev server_test.sh` or `migrate_test.sh` |
| Test the deploy key; creates and removes the user `elora-deploy` | `sudo deploy/tests/deploy_key_test.sh` |
| Follow the installation guide on a clean Debian, in a privileged container | `deploy/tests/install_guide_test.sh elora:dev` |
| Test the release steps; the second needs Docker | `scripts/tests/release_test.sh` and `scripts/tests/release_image_test.sh` |

To run the same checks as GitHub before pushing, see [the checks](../.claude/skills/run-checks/SKILL.md).

## From a change to production

1. Work on a branch and open a pull request to `main`. GitHub runs all checks. They also start the image with a real database, update a test server with it, and move an old installation into Docker.
2. Merge when the checks pass. `main` is always ready to be released.
3. Push a version tag. GitHub builds and tests the image and prepares a draft release.
4. The owner approves. The release becomes public, and the owner's server is updated first if that is switched on.

## Releases

A tag `vX.Y.Z` on a commit of `main` starts a release. In Claude Code, `/release` prepares it, and pushes it if your GitHub login may do that. Only the owner's account may push or delete version tags. By hand:

```bash
git fetch origin
git tag -a --cleanup=whitespace -F message.txt v1.28.0 origin/main
git push origin refs/tags/v1.28.0
```

The first line of `message.txt` is a title. What follows after an empty line appears in the release as "Before you update".

**Never publish a release by hand on GitHub's page.** It would have no tested image, and `sudo elora update` would not find it.

What GitHub does then ([release.yml](../.github/workflows/release.yml), with the steps in [release.sh](../scripts/release.sh)):

| Step | If it fails |
|---|---|
| Checks the tag: well formed, newer than the last release, on `main`. Checks that approval is set up | Nothing exists yet. Solve it and re-run, or make another tag |
| Runs all checks | The same |
| Builds the image once, tests exactly that image, writes the draft release | If the problem was temporary, "Re-run failed jobs". Otherwise fix it and make the next version |
| **Waits for approval**, 30 days at most | |
| Updates the owner's server, if switched on | The release stays a draft. The message says what to do |
| Moves `latest` and makes the release public | "Re-run failed jobs" |

- To continue a failed run, use **Re-run failed jobs**. The image is never built twice: a second try uses the one that exists.
- Edit the notes of the draft while it waits. A second run does not change them.
- Approve or reject a release before you push the next tag. Only one can wait.
- `v1.28.0-rc.1` is a pre-release. It goes through the same steps, but never reaches the server, and `latest` does not move.
- Never move or reuse a tag. Make the next version.

**If you reject a release**, delete these three things, and give the next try a new number:

- its draft;
- its image (on GitHub: Packages, `eloravpnmanager`, the version). The deploy key can install every newer release image that exists;
- its tag: `git push origin --delete v1.28.0`. The upgrade test in CI starts from the newest tag, so it would test an upgrade from a version nobody has.

### Set up once, as the owner of the repository

1. **Settings, Environments, New environment:** `production`. Add yourself as required reviewer, and switch off "Allow administrators to bypass configured protection rules". Leave "Prevent self-review" off: you push the tag and approve it, so nobody could approve otherwise. Under "Deployment branches and tags", choose "Selected branches and tags" and add the **tag** rule `v*`. Without a reviewer, every release stops at the first step.
2. **Settings, Rules, Rulesets, New tag ruleset:** target `v*`, restrict creations, updates and deletions, with only the repository's administrators on the bypass list. Do this before the first release.
3. After the first image exists: **Packages, `eloravpnmanager`, Package settings, Change visibility, Public.** Until then, servers cannot download it.

**The approval prevents accidents. It does not stop a person who can push to this repository:** they could change the workflow on a branch and replace the public image. Give write access only to people you trust that much. The keys of your server stay safe, because only an approved run for a version tag can read them.

### Update the owner's server on approval

Until `DEPLOY_ENABLED` is `true`, an approval only publishes the release. The server must already run Elora in Docker. SSH must be reachable from the internet, because GitHub's addresses change.

1. On your computer, make a key for this purpose only, and press Enter twice for no passphrase: `ssh-keygen -t ed25519 -C elora-deploy -f elora-deploy-key`
2. Copy `elora-deploy-key.pub` to the server and run `sudo elora install-deploy-key elora-deploy-key.pub`. The key can start updates and nothing else.
3. Read the server's own key **on the server**, so that nobody in between can replace it: `cat /etc/ssh/ssh_host_ed25519_key.pub`
4. In the environment `production`, add these as **environment** secrets, not repository secrets. Only an approved job can read them.

   | Secret | Value |
   |---|---|
   | `DEPLOY_HOST` | The server's address. With another SSH port: `ssh://server.example.com:2222` |
   | `DEPLOY_USER` | `elora-deploy` |
   | `DEPLOY_KEY` | The whole file `elora-deploy-key` |
   | `DEPLOY_KNOWN_HOSTS` | One line: the address, a space, then the first two parts of the key from step 3. With another port, write the address as `[server.example.com]:2222` |

5. Delete `elora-deploy-key` from your computer.
6. Under **Settings, Secrets and variables, Actions, Variables**, set `DEPLOY_ENABLED` to `true`.

Set it back to `false` to update by hand again. What the exit codes of an update mean: [Update and roll back](deployment/update-and-roll-back.md#if-it-fails).
