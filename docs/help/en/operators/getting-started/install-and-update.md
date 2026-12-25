# Install and update

Install Elora on your own server, and update it later without losing your data.

Elora, its database and the web server run in Docker. All commands on this page are for the server's command line.

## Before you start

- A server with Debian 12 or Ubuntu 22.04 or newer, an Intel or AMD processor, 2 GB of memory and 10 GB of free disk space. You need root access.
- A domain that points to the server.
- Ports 80 and 443 must be free and open. Elora uses them to get the certificate for `https` and to renew it by itself. If a 3x-ui inbound or a website on the same server uses one of them, give it another port first.

**If this server already has an Elora from before version 1.28.0, installed without Docker, do not install.** A new install starts with an empty database. Follow [Move an old server into Docker](https://github.com/NaderJafari/EloraVPNManager/blob/main/docs/deployment/migrate-to-docker.md) instead.

## Install

1. If the command `docker compose version` does not print a version, install Docker:

```bash
curl -fsSL https://get.docker.com | sudo sh
```

2. Get the server files:

```bash
sudo docker run --rm --user 0 -v /opt/elora:/out ghcr.io/naderjafari/eloravpnmanager:latest server-files
```

3. Install, with your own domain:

```bash
sudo /opt/elora/elora install --domain panel.example.com
```

4. At the end it prints the panel address, the user name `admin` and the password. The password is shown only this once, so save it in a safe place. This first admin is an owner, who can do everything.
5. Open the panel address in your browser and sign in. The first certificate can take a minute. Then choose your own password, as shown below.

These options can be added to the install command:

| Option | Meaning |
|---|---|
| `--port 8080` | The panel also answers on this port, and customer links use it. Ports 80 and 443 are still needed |
| `--http --port 8080` | No domain and no `https`. Use the IP address of the server as `--domain`. Passwords then travel without protection, so use it only for a test |

## Update

1. Read the [release notes](https://github.com/NaderJafari/EloraVPNManager/releases) of the new version.
2. Choose a quiet time, because the panel, the links and the bots stop during the update. Then run:

```bash
sudo elora update
```

3. Wait until it finishes. It makes a backup first. If the new version does not work, the old one normally comes back by itself. Otherwise the message says what to do.

The page [Update and roll back](https://github.com/NaderJafari/EloraVPNManager/blob/main/docs/deployment/update-and-roll-back.md) explains each result and how to go back.

## Make a backup

```bash
sudo elora backup
```

It prints the folder of the backup. The newest 10 backups stay on the server. There is no automatic daily backup.

Copy backups to another computer, because they are lost together with the server. They contain customer data and passwords, so keep them private. [Backups](https://github.com/NaderJafari/EloraVPNManager/blob/main/docs/deployment/backups.md) shows how to copy one, restore one and make one every night.

## Change your password

1. In the panel, open your profile with your name at the bottom of the menu.
2. Open the **Security** tab, enter the current password and a new one, and press **Change password**.

If you forgot your password, another owner can reset it on the **Admins** page. If no owner can sign in, run this on the server, with your own user name in place of `admin`:

```bash
sudo elora reset-owner admin
```

It prints a new temporary password, signs this admin out everywhere and unlinks their Telegram. Link it again after you sign in.

`SUDO_PASSWORD` in the file `/opt/elora/.env` only creates the first owner. Changing it later does nothing.

## Check that it worked

```bash
sudo elora status
```

The last line is `Health: ok`, and the panel opens in the browser. The same command shows the version.

## If something goes wrong

- **The panel does not open.** Check that the domain points to the server and that the firewall of your provider allows ports 80 and 443. Then read the messages of the web server with `sudo elora logs caddy`.
- **The panel opens, but something does not work.** Read the messages of Elora with `sudo elora logs --tail 200 elora`.
- **The user name or password is refused.** Check the keyboard language and Caps Lock. If you forgot the password, see "Change your password" on this page.
- **The installation stops with an error.** The message says why. Fix it and run the same command again.
- **The update stops with an error.** Read the message first. The details are in `/opt/elora/last-run.log`.

## Related pages

- [First setup](first-setup.md)
- [Manage admins](../how-to/manage-admins.md)
- [Settings](../reference/settings.md)
