# Move an old server into Docker

[فارسی](migrate-to-docker.fa.md)

For a server where Elora was installed with `install.sh`, in `/opt/elora-vpn`. The new version is at least 1.28.0. **Do not do a fresh install on this server:** it starts with an empty database.

What stays the same: customers, accounts, orders, payments, balances, passwords, the bot, and the addresses of subscription links.

How your data is protected:

- The old database and the old folder are only read. They stay on the server until you delete them yourself.
- After copying, the number of rows of every table is compared with the original. After the database is prepared for the new version, customers, accounts, orders, payments, transactions and the sum of all balances are compared again. If anything differs, the old version comes back.
- Never do two Eloras run with bots and jobs at the same time.

Plan a quiet hour. Elora is offline only during step 5, about as long as the rehearsal takes.

## You need

- Debian 12 or Ubuntu 22.04 or newer, an Intel or AMD processor (`amd64`), and free disk space for three copies of the database and 3 GB.
- PostgreSQL 17 or older on this server. `check` looks at it.
- Root access with SSH.
- For HTTPS: a domain that points to this server, and ports 80 and 443 reachable from the internet. Not with a CDN in front: see below.

### With a CDN in front, such as ArvanCloud or Cloudflare

When customers' links have no port (`https://sub.example.com/api/sub`), and the old Elora answers over HTTPS on another port, for example 8443, something in front connects the two. `check` recognizes this and says that the port stays. Then:

- Elora in Docker answers on the same port with a copy of the same certificate. **Change nothing in the CDN's panel,** neither the port nor the protocol.
- This server needs no new certificate, and the domain does not have to point to it.
- If the certificate has expired or is for another name, the CDN accepts that today. Keep it that way: do not turn on a check of the origin's certificate, such as "Full (strict)" at Cloudflare.
- Elora does not renew this certificate. Step 7 shows how to replace it.

If the CDN connects over HTTP, or customers' links contain the old port, this does not apply, and Elora needs a certificate of its own. If `prepare-https` then fails, do not switch, and ask for help.

## 1. Make a backup and copy it to another computer

```bash
sudo sh -c 'cd / && umask 077 && runuser -u postgres -- pg_dump --format=custom elora_db > /root/elora-before-docker.dump'
sudo cp /opt/elora-vpn/.env /root/elora-before-docker.env
sudo ls -l /root/elora-before-docker.dump
```

The file must not be empty. If your database has another name, it is at the end of `SQLALCHEMY_DATABASE_URL` in `/opt/elora-vpn/.env`. Copy both files to your computer. They contain customer data and passwords: keep them private.

## 2. Install Docker and get the server files

If `docker compose version` prints a version, skip the first command. It is Docker's own script; [other ways](https://docs.docker.com/engine/install/).

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo docker run --rm --user 0 -v /opt/elora:/out ghcr.io/naderjafari/eloravpnmanager:latest server-files
```

This does not start anything and does not touch the old version.

## 3. Check and rehearse

```bash
sudo /opt/elora/elora migrate check
```

It changes nothing. Solve every line with `PROBLEM`, and read every line with `note`.

| Message | What to do |
|---|---|
| A port is used by `nginx` or another web server | If the old Elora needs it, add `--stop nginx` to `check` and `rehearse`. The switch then stops it too. If something else needs it, for example a website or an x-ui inbound on port 443, that has to use another port first. HTTPS also needs port 443 for UDP |
| The Telegram proxy or an x-ui server has an address of this server itself | `localhost` means something else inside Docker. In the old panel, enter the server's public address |
| `SUBSCRIPTION_BASE_URL` is wrong | Correct it in the old panel's settings. It is the start of your customers' links |
| `/opt/elora-vpn/.env` is missing, or the service has another name | Add `--from <folder>` or `--service <name>` |

Then try the move with a copy of the data. The old version keeps running. The copy has no bots, no jobs and no internet, and is deleted at the end.

```bash
sudo /opt/elora/elora migrate rehearse
```

It prints how long it took, and the numbers that were the same. Compare them with your panel. If it fails, nothing has happened to the old version: read `/opt/elora/last-run.log`.

## 4. Get the certificate early

```bash
sudo /opt/elora/elora migrate prepare-https
```

The old version keeps running on its own port. A problem with the domain or a firewall shows up now, and not while Elora is offline.

**If the old version itself uses port 80 or 443, this step refuses.** Then the certificate is requested during the switch, which is a risk: until it arrives, links with `https://` do not open. Before the switch, make sure that the domain points to this server and that your provider's firewall allows ports 80 and 443.

If your links have no domain, or a CDN is in front, there is nothing to prepare.

## 5. Switch

```bash
sudo /opt/elora/elora migrate switch
```

It stops the old version, copies the data once more, compares it, checks the new version, and starts it. It goes on if your connection drops: then look at `/opt/elora/last-run.log`.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | Elora runs in Docker | Go on with step 6. If it says that the address does not open from this server, open a customer's link on your phone at once, and go back if that fails too |
| 10 | Refused. The old version kept running | Read the message, solve it, try again |
| 20 | Failed. The old version runs again, with the same data | Read `/opt/elora/last-run.log` and report the problem |
| 30 | You have to decide | Read the message: it has the commands to finish or to go back |

If the server itself restarted during the switch, run the same command again.

## 6. Confirm

Do this at once:

1. Log in to the panel, with the same password as before.
2. Look at the customers, the last orders and a few balances.
3. Open the subscription link of an existing customer.
4. Send the bot a message.
5. Run `sudo elora status`.

From now on, use the commands in [Install Elora](install.md#useful-commands), [Backups](backups.md) and [Update and roll back](update-and-roll-back.md). **Never run `install.sh` on this server again.**

## Go back

If something is wrong and you cannot solve it:

```bash
sudo /opt/elora/elora migrate go-back
```

**The old version comes back with its data from the moment of the switch. Orders, payments, customers and changes since then are not in it.** So decide soon, before customers use the new version. Admins added and passwords changed since then are not there either: sign in with the password from before the switch. The data in Docker is saved first, in `/opt/elora/backups`. Copy that backup to another computer.

If the old version does not start, Elora in Docker starts again by itself. If the server restarts meanwhile, run the same command again.

To try the move again later, start with step 3.

### If Docker itself does not work

Only when `go-back` cannot run. Docker must stay off, or two Eloras would answer your customers.

```bash
sudo systemctl disable --now docker.socket docker.service
sudo rm /opt/elora/old-version-off /etc/systemd/system/elora-vpn.service.d/moved-to-docker.conf
sudo systemctl daemon-reload
sudo systemctl enable --now elora-vpn
```

If you used `--stop`, start those services in the same way, for example `sudo systemctl enable --now nginx`. Before you start Docker again, ask for help.

## 7. Clean up, after two weeks or more

As long as the old version is there, you can go back to it. When you no longer want that, make a new backup with `sudo elora backup` and copy it to another computer. **After these commands there is no way back to the old version.**

First look up the name of the old database: it is at the end of `SQLALCHEMY_DATABASE_URL` in `/opt/elora-vpn/.env`. If it is not `elora_db`, put its name in the `dropdb` line.

```bash
sudo rm -r /etc/systemd/system/elora-vpn.service /etc/systemd/system/elora-vpn.service.d
sudo systemctl daemon-reload
sudo runuser -u postgres -- dropdb elora_db
sudo rm -r /opt/elora-vpn
sudo rm /opt/elora/migrate.state
```

If only Elora used certbot on this server, stop its renewals too. Caddy renews the certificate now. **Not with a CDN in front:** there, nothing renews the copy in `/opt/elora/certificate`. If the CDN checks certificates, replace `cert.pem` and `key.pem` in that folder before they expire, and run `sudo docker restart elora-caddy-1`.

```bash
sudo systemctl disable --now certbot.timer
```

Delete the files of step 1 from the server: `/root/elora-before-docker.dump` and `/root/elora-before-docker.env`.

## The old `install.sh`

New versions no longer have it. For an emergency on a server that was not moved, this command installs 1.27.3 again and keeps the settings and the data. **Never leave out `--update`:** without it, the script replaces the installation with a new one.

```bash
curl -fsSL https://raw.githubusercontent.com/NaderJafari/EloraVPNManager/v1.28.0/install.sh | sudo bash -s -- --update --version v1.27.3
```

The copy inside v1.27.3 looks for the repository under its old owner and stops.
