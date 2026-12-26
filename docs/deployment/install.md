# Install Elora on a new server

Elora, its database and the web server run in Docker. This works from version 1.28.0. Do not follow this guide on a server that was installed with `install.sh`: it starts with an empty database. [Move that server into Docker](migrate-to-docker.md) instead.

## You need

- A server with Debian 12 or Ubuntu 22.04 or newer, an Intel or AMD processor (`amd64`), 2 GB of memory and 10 GB of free disk space.
- A domain whose address (its DNS A record) is this server.
- Ports 80 and 443 free and reachable from the internet. HTTPS certificates are requested through them and renew by themselves.

## 1. Install Docker

If `docker compose version` prints a version, skip this step. Otherwise use [Docker's own instructions](https://docs.docker.com/engine/install/), or their script:

```bash
curl -fsSL https://get.docker.com | sudo sh
```

## 2. Install Elora

Get the server files. They come out of the Elora image.

```bash
sudo docker run --rm --user 0 -v /opt/elora:/out ghcr.io/naderjafari/eloravpnmanager:latest server-files
```

Install, with your own domain:

```bash
sudo /opt/elora/elora install --domain panel.example.com
```

At the end it prints the panel's address, the user `admin` and a password. **The password is shown only once.** It is also in `/opt/elora/.env`.

Sign in and change this password: press your name at the bottom of the menu, then **Security**. The login in `.env` only creates this first owner, so changing it there later does nothing. Give other people their own login on the **Admins** page.

The first certificate can take a minute. If the panel does not open:

```bash
sudo elora logs caddy
```

<!-- deploy/tests/install_guide_test.sh runs the commands above on a clean Debian -->

### Other ways to install

| You want | Add to `elora install` |
|---|---|
| Another port besides 443, also used in subscription links | `--port 8080` |
| No domain and no HTTPS. Passwords then travel unprotected: only for a test | `--http --port 8080`, with the server's IP address as `--domain` |

## 3. Protect the server

- **Never publish Elora's own port, 8000.** Only the web server (Caddy) may reach it. Do not add `ports:` to `elora` or `postgres` in the Compose files.
- Docker opens its published ports by itself, past the rules of `ufw`. Use your provider's firewall to limit access.
- Copy backups to another computer: see [Backups](backups.md).

## The server's files

Everything is in `/opt/elora`.

| File | What it is |
|---|---|
| `.env` | Elora's settings. Settings saved in the panel win over these. After a change: `sudo docker restart elora-elora-1` |
| `compose.env` | Version, domain, port, time zone and database password. `compose.env.example` explains each line. Do not change the time zone later: expiry dates are stored in local time. A change needs [new containers](#apply-a-change-in-composeenv) |
| `backups/` | See [Backups](backups.md) |
| `last-run.log` | Details of the last updates and restores |
| `certificate/`, `config.json` | Only on some servers that were moved into Docker: the certificate for a CDN, and changes to the web panel's own configuration. Updates keep them |
| `migrate.state`, `old-version-off` | Only on servers that were moved. They keep the old version off: do not delete them before the [clean-up](migrate-to-docker.md#7-clean-up-after-two-weeks-or-more) |
| the rest | Belongs to Elora. Every update replaces it |

### Apply a change in `compose.env`

`docker restart` does not apply it. This creates the containers again. Elora is offline for a moment, and the data stays.

```bash
cd /opt/elora
sudo docker compose --env-file compose.env -f compose.yaml -f compose.https.yaml up -d --wait
```

Before `up`, name the files that fit this server. **If you leave one out, its port or certificate is gone until you repeat the command with it.**

| File | When |
|---|---|
| `-f compose.https.yaml` | `ELORA_SITES` has a domain with automatic HTTPS. Leave it out when every address starts with `http://` or `https://:` |
| `-f compose.port.yaml` | `ELORA_PORT` is not empty |
| `-f compose.certificate.yaml` | `ELORA_SITES` has `https://:` and a port |
| `-f compose.config.yaml` | `/opt/elora/config.json` exists |

## Useful commands

| To | Run |
|---|---|
| See version and health | `sudo elora status` |
| Read the last messages | `sudo elora logs` |
| Follow Elora's messages | `sudo elora logs --follow elora` |
| Get in when no owner can sign in. Prints a new temporary password for this user | `sudo elora reset-owner admin` |
| See all commands | `elora help` |

Next: [Update and roll back](update-and-roll-back.md).
