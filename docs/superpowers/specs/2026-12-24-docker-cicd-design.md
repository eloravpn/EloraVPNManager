# Docker and full CI/CD: design

Date: 2026-12-24. Status: proposal, nothing built. Audited at commit `90ac21b` (v1.27.3).

Marks: **[owner]** = asked for or chosen by the owner. **[call]** = my proposal, open to correction. Everything is a **[call]** unless marked.

## 1. Intent

**[owner]**
- Audit the current CI/CD and put full CI/CD in place.
- Run the project in Docker: Caddy, Elora and PostgreSQL all in containers.
- A release reaches the live server only after the owner approves it.
- Remove the legacy install scripts and provide a migration document.
- Add or update the project docs and the agent docs, so they match the new development cycle.

**Why (my reading):** releases are frequent (v1.27.0 to v1.27.3 all came out on 24 December 2026) and each one is a manual update of a live system that handles money. Shipping should stay fast without risking that system.

**Live setup [owner]:** one server, running only Elora, with a certificate from certbot. x-ui panels are on other machines.

## 2. Audit of today

| # | Finding | Where | Effect |
|---|---|---|---|
| C-01 | `main` has no protection or rulesets | GitHub settings | A failing change can be merged |
| C-02 | A release does not run or require the tests | `release.yml` | Broken code can be released |
| C-03 | Migrations never run against PostgreSQL in CI; only the number of heads is tested | `ci.yml`, `tests/test_migration_heads.py` | A broken migration first fails on a live server |
| C-04 | The release is public before its zip is attached | `release.yml` | An install during that gap fails |
| C-05 | An update makes no database backup | `install.sh` | No way back after a bad migration |
| C-06 | A failed update stops halfway, with new files over the old version | `install.sh` | Manual repair under pressure |
| C-07 | No deployment: every server is updated by hand | | Slow, easy to forget a step |
| C-08 | The app runs as root | `install.sh` | A break-in owns the server |
| C-09 | No formatting check, dependency updates or vulnerability report | `.github/` | Known problems go unseen |
| C-10 | `requirements.txt` is UTF-16 | repo root | Many tools cannot read it |

## 3. Goals, non-goals, anti-goals

**Goals**
- Nothing merges to `main` unless every required check passes.
- The image that was tested is the image that runs in production, byte for byte.
- One approval deploys a release, with a database backup and automatic recovery if it does not come up.
- A new server needs Docker, a few files and one command.
- An existing `install.sh` server can move to Docker by following one guide, and can go back.
- A person or an agent can learn the whole cycle from the docs in the repo.

**Non-goals**
- Python 3.10+ or Pydantic v2. The move keeps Python 3.9, so a problem has one possible cause. This is the next project.
- Zero-downtime updates or more than one copy of the app. Scheduled jobs and bot polling allow one process only.
- A staging server, Kubernetes, and scheduled off-site backups.
- ARM servers. The image is `linux/amd64` only.

**Anti-goals: this fails if**
- a customer's existing subscription link stops working;
- an order or payment is lost by an update or a rollback;
- two copies of the bot or the scheduled jobs ever run against live data;
- a rehearsal or a test sends a customer a message or changes an x-ui panel;
- updating needs knowledge that is only in someone's head.

## 4. Approaches considered

| | Trade-off |
|---|---|
| **A. Caddy, Elora and PostgreSQL in Docker (picked by the owner)** | Fully replaces `install.sh`; certificates renew themselves. Cost: a one-time database copy |
| B. Elora and PostgreSQL in Docker, certbot stays | Closest to today. Certificates stay a manual setup, and Elora must restart after each renewal |
| C. Only Elora in Docker | The data never moves. PostgreSQL stays a manual install, so much of `install.sh` remains |

For delivery, the owner chose "deploy after approval" over updating by hand.

## 5. The running system

```
customer / admin ── 80, 443, old port ──► caddy ──► elora ──► postgres
                                            │         │          │
                                       certificates   │       database
                                                 .env, config.json
```

- **Only Caddy publishes ports.** Elora and PostgreSQL are reachable only on the private Docker network. Elora trusts forwarded headers from anyone (`main.py`), so its port must never be published.
- **Old port.** Caddy serves the same domain on 443 and on the old port with the same certificate. Subscription links contain the port. `SUBSCRIPTION_BASE_URL` is not changed by the move.
- **Caddy needs ports 80 and 443** reachable from the internet to get certificates. Its data directory is a persistent volume.
- **A server without a domain** is served over plain HTTP on its port, as today.
- **The image** holds the backend and the panel built from the same commit, plus a generated `version.py`, which the panel's version display already reads. It runs as a non-root user and contains no `.env`.
- **Restart from the panel** stops the process, and Docker's restart policy starts it again, as systemd does today.
- **Logs** go to `docker compose logs`, with size-limited rotation.

### Behaviour the app must gain

1. **Port, host and SSL saved in the panel are ignored in Docker.** Today those database settings override `.env`, so changing the port in the panel would cut Elora off from Caddy. In Docker the values are fixed, and the Settings page says they are managed by Docker instead of offering fields that do nothing.
2. **Wait for the database before starting.** Settings are read once at import, and a database error is swallowed (`src/config_setting/utils.py`). After a server reboot, Elora could start before PostgreSQL and run with no bot and default settings. The container waits for the database first, and stops with a clear error if it never comes.
3. **Health endpoint** `GET /api/health`: 200 only when the database answers and its migration version matches the code. It returns a status and nothing else.
4. **Check mode:** a setting that starts the app with no bots and no scheduled jobs. CI, the rehearsal and the deploy health check use it. Bot tokens can come from the database, so blanking `.env` is not enough.

### Configuration files on the server

| File | Read by | Holds |
|---|---|---|
| `compose.env` | Docker Compose | Version, domain, old port, time zone, database password |
| `.env` | Elora | Everything it holds today |

`install` creates both files before the first migration, because some migrations copy values from `.env` into the database settings.

They are separate because Compose treats `$` in values as a variable, so an existing password could be changed silently. Elora's `.env` is mounted as a file and read exactly as today. Compose passes only the database address, which wins over the one in `.env`. `compose.env` is readable by the server's administrator only. `.env` is readable by the container's user (`10001`) only, because Elora reads it itself.

## 6. From change to production

```
Pull request ─► required checks ─► merge to main
Tag vX.Y.Z   ─► same checks ─► build image ─► test that image ─► publish it
             ─► draft release ─► WAIT FOR APPROVAL
Approve      ─► deploy ─► publish the release, move "latest"
```

### Checks on every pull request

| Check | Blocks merging |
|---|---|
| Backend tests | Yes |
| Black formatting | Yes |
| Panel tests and build | Yes |
| Help docs check (arrives with [PR 141](https://github.com/eloravpn/EloraVPNManager/pull/141)) | Yes |
| Migrations on real PostgreSQL: from empty, and from the last release's schema | Yes |
| Image builds, starts in check mode with PostgreSQL and Caddy, and answers `/api/health`, the panel page and `/api/version` | Yes |
| Vulnerability report for packages and image | No: 85 known advisories need Python 3.10+ or have no fix |

`main` accepts changes only through a pull request with these checks passing. No second reviewer is required, because there is one owner. Dependabot proposes grouped weekly updates for the panel and the workflows. Backend packages follow with the Python upgrade, because Dependabot no longer supports Python 3.9.

Black reports 32 files today. Stage 1 formats them in a commit of its own. Committed Alembic revisions are left alone and excluded from the check.

### Release

- Pushing a tag `vX.Y.Z` on a commit of `main` starts it. This replaces "publish the release first" and closes C-04.
- The image goes to GitHub's container registry (`ghcr.io/eloravpn/eloravpnmanager`), is public, and is deployed by digest.
- The workflow creates a **draft** release with generated notes. The owner can edit "Before you update" before approving.
- The release becomes public, and `latest` moves, only after the owner's server is healthy. Other operators therefore never get a version that failed there.
- If the owner rejects it, the draft and the version's image remain, and nothing else changes.

### Deploy

GitHub's `production` environment has the owner as required reviewer. The server's SSH key is a secret of that environment, so no job can read it before approval.

1. Download the new image while the old version still runs.
2. Stop Elora and close public access. Customers and the bot are offline from here.
3. Back up the database and the server files.
4. Run the migrations.
5. Start the new version in check mode and wait for `/api/health`.
6. Healthy: start normally, open public access, check health again.

| Failure | What happens |
|---|---|
| Before step 2 | Nothing changed; the old version keeps running |
| Steps 2 to 5 | Automatic: restore the backup, start the old version, mark the deployment failed. Nothing is lost, because nothing could be written |
| After step 6 begins | No automatic restore, because real orders may exist. The deployment is marked failed, with the exact manual commands to go back |

Only one deployment runs at a time. The last ten backups are kept on the server. They contain customer data, so only the administrator can read them. They do not protect against losing the server itself.

### Server access

- A separate deploy user whose key can run one command only: deploy a given version. It gets no shell.
- The command accepts only a well-formed version and image digest.
- The server's host key is pinned in GitHub.
- Workflows use the minimum permissions, third-party actions are pinned to a commit, and pull requests from forks never receive secrets.

### One server command

`elora` is a small script on the server: `install`, `update [version]`, `backup`, `restore <file>`, `status`, `logs`, and `migrate` for old installations. The deployment runs the same `update` other operators run by hand, so there is one tested path. Server files (compose file, Caddy config, this script) ship with each release and are updated together with the image. An operator's own configuration files are never overwritten.

## 7. Moving an existing server

Guide: `docs/deployment/migrate-to-docker.md`, in English and Persian, because operators write to the project in Persian.

1. **Check:** Docker present, free disk space, ports 80 and 443 usable, domain points here, old version known. Warn about any `localhost` address in the settings, the Telegram proxy or the x-ui hosts, since those stop working inside a container.
2. **Rehearse** while the old version still runs: copy the database into a separate, temporary PostgreSQL, migrate it, start the app in check mode, compare row counts and the total of customer balances, then delete the copy. Report how long it took.
3. **Get the certificate early:** if the old version does not use ports 80 and 443, start Caddy on them while the old version still serves its own port. A certificate problem then shows up before any downtime. Otherwise Caddy gets it during the switch, and the guide says this adds risk.
4. **Switch:** stop and disable the old service, take a final dump, restore it, migrate, compare the same figures, health check, start normally.
5. **Confirm:** log in to the panel, open one existing subscription link on the old port, send the bot a message.
6. **Go back** if anything is wrong: stop Docker, start the old service. The old database and `/opt/elora-vpn` are never changed. Once customers have used the new system, going back loses what they did since, and the guide says so.
7. **Clean up** by hand after at least two weeks: the old service, database, folder, and certbot's renewal.

The new installation lives in `/opt/elora`, beside the old one. A customised `static/config.json` is carried over.

**Removing `install.sh`:** it is deleted from `main` only after the owner's server runs on Docker. From then on the old update command fails for every old server. The file stays available at the last tag that has it, and the guide gives that link for emergencies. New releases have no zip.

## 8. Documentation

| File | Change |
|---|---|
| `README.md` | Install, update, HTTPS, logs and restart rewritten for Docker; remove the statements that are no longer true |
| `docs/deployment/` | New: install, update and roll back, backups, migrate to Docker (English and Persian) |
| `docs/development.md` | New: local setup with Docker, the cycle from branch to production, how to cut a release |
| `docs/ROADMAP.md` | Add this project; correct phases still marked "not released" |
| `panel/README.md` | Remove the old separate repository and the `admin` default password |
| Panel help for host, port and SSL | Updated in both languages, following PR 141's rules |
| `CLAUDE.md` | Commands, layout, branch and release rules, "never publish Elora's port", "never run bots or jobs against copied live data" |
| `AGENTS.md` | New, short: points other agents to `CLAUDE.md`, so there is one source |
| `.claude/skills/run-checks` | Same checks as CI, including migrations and the image |
| `.claude/skills/create-migration` | Uses the Docker development database |
| `.claude/skills/release` | New: prepares and tags a release. Only the owner can start it, and it never approves a deployment |

Each stage below updates the docs it affects in the same pull request.

## 9. Order of work

Each stage is its own pull request and leaves the project working.

0. **First:** merge PR 141, and decide on the local package upgrade commit `3496420`. Both change files this work changes.
1. **Checks:** the table in section 6 except the image, `requirements.txt` to UTF-8, then protection of `main`.
2. **Docker:** the image, the compose files, the four app behaviours, local development, the image check.
3. **Release and deploy:** the tag workflow, the `elora` command, backup and recovery. Tested on a throwaway machine (below), including a deliberately broken migration and a version that never becomes healthy.
4. **Move the live server:** the guide, a rehearsal, then the switch, which the owner runs.
5. **Remove the old way:** `install.sh`, the zip, the old docs.

**Between stages 3 and 5** both kinds of server exist. The new release workflow also builds the zip and attaches it before the release goes public, as its only file, because `install.sh` downloads the first one. The old release workflow is removed in stage 3. The deploy step stays switched off until the live server has moved, and until then the owner's approval only publishes the release.

**The throwaway machine** is a local Linux virtual machine or WSL, so no server has to be rented.

**Only the owner can do:** create the deploy user on the server, add the SSH key and host key to GitHub, approve deployments, run the switch in stage 4. SSH must be reachable from GitHub's machines, whose addresses vary. Repository settings, such as protecting `main`, are changed only with the owner's go-ahead.

## 10. Done when

- A pull request with a failing test, a broken migration or an image that does not start cannot be merged.
- Tagging and approving a release updates the live server with no other step.
- On the throwaway machine, both deliberate failures in stage 3 end with the old version running and the same data as before.
- The live server runs on Docker, and an old subscription link still works on its old port.
- After a reboot, the panel, bot and jobs come back without help.
- `install.sh` and every instruction that mentions it are gone from `main`, except in the migration guide.

## 11. Left to the builder

Dockerfile structure and base image variants, exact PostgreSQL 17 and Caddy 2 patch versions, file names inside `deploy/`, health check timings, the vulnerability scanner, workflow file layout, and how check mode is switched on.
