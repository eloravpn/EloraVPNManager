# Install and update

Install Elora on your own server, and update it later without losing your settings.

## Before you start

- A server with Ubuntu or Debian and Python 3.9 or newer, for example Ubuntu 22.04 or Debian 12. You need root access.
- A domain that points to the server. An IP address works for a trial, but a domain lets you move to another server later without breaking the links of customers.
- The port of the panel must be open. The default is 8080.

## Install

1. Sign in to the server and run this command with your own domain:

```bash
curl -fsSL https://raw.githubusercontent.com/eloravpn/EloraVPNManager/main/install.sh | sudo bash -s -- --domain your-domain.com --port 8080
```

2. Wait until it finishes. It installs the database, the latest release and a service named `elora-vpn` that starts with the server.
3. At the end it prints the panel address, the admin user name and the admin password. Save them in a safe place.
4. Open the panel address in your browser and sign in.

These options can be added to the command:

| Option | Meaning |
|---|---|
| `--domain` | The domain of the panel. Without it, the IP address of the server is used |
| `--port` | The port of the panel, 8080 by default |
| `--protocol` | `http` or `https`, used in the addresses. It does not make a certificate. Set the certificate files on the **Settings** page |
| `--version` | A given release instead of the latest one |
| `--db-name`, `--db-user`, `--db-pass` | Your own values for the database |

## Update

1. Make a copy of the database. The update does not do this for you:

```bash
sudo -u postgres pg_dump elora_db > elora_db.sql
```

2. Run the update:

```bash
curl -fsSL https://raw.githubusercontent.com/eloravpn/EloraVPNManager/main/install.sh | sudo bash -s -- --update
```

3. Wait for it to finish. The service restarts by itself. The version at the bottom of the **Dashboard** page shows the new release.

The update keeps your `.env` file and all data. It puts a copy of the old program files in a folder such as `/opt/elora-vpn_backup_20260101_120000`. That copy has no database and no `.env` file.

Do not run the command without `--update` on a server that already has Elora. It makes a new `.env` file, with a new admin password and without your own changes.

## Change the admin password

1. Open the file `/opt/elora-vpn/.env` on the server.
2. Change the value of `SUDO_PASSWORD`. An empty value, or `admin`, turns off the sign-in.
3. Restart the service:

```bash
sudo systemctl restart elora-vpn
```

## Check that it worked

`systemctl status elora-vpn` shows the service as active, and the panel opens in the browser.

## If something goes wrong

- **The panel does not open.** Check that the port is open in the firewall, then read the end of the file `/var/log/elora-vpn/elora-vpn.log`.
- **The user name or password is refused.** Look at `SUDO_USERNAME` and `SUDO_PASSWORD` in the `.env` file, and restart the service after a change.
- **The installer stops with an error.** The last line says why. Fix it and run the same command again.

## Related pages

- [First setup](first-setup.md)
- [Settings](../reference/settings.md)
