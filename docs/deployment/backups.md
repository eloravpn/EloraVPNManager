# Backups

For servers that run Elora in Docker.

## Make a backup

```bash
sudo elora backup
```

It prints the folder of the backup. Elora keeps running meanwhile. Every update and every restore makes one too.

Backups are in `/opt/elora/backups`. The newest 10 are kept: `elora backup` and successful updates delete the older ones. Copy a backup you want to keep to another place.

A backup holds the database, all settings and the version. Certificates that Caddy requested are not in it: they are requested again. With a [CDN in front](migrate-to-docker.md#with-a-cdn-in-front-such-as-arvancloud-or-cloudflare), the backup also holds the certificate and its private key from `/opt/elora/certificate`.

**A backup contains customer data, passwords and bot tokens.** Only root can read the folder. Protect copies the same way.

## Copy it to another computer

Backups on the server do not help when the server itself is lost. This makes one file:

```bash
sudo tar -C /opt/elora/backups -czf /root/elora-backup.tar.gz <folder>
```

Move that file to another computer, then delete it from the server.

There is no automatic daily backup. To make one every night at 4:00, add this line with `sudo crontab -e`. With the limit of 10, you then have the last ten days.

```
0 4 * * * /opt/elora/elora backup >/dev/null
```

Nobody is told when a nightly backup fails. Look now and then whether the newest folder is from last night: `sudo ls /opt/elora/backups`.

## Restore a backup

```bash
sudo elora restore /opt/elora/backups/<folder>
```

**This replaces the present data and settings, and returns to the version of the backup.** What was added since is gone from Elora. The present state is backed up first, so you can go back to it. If restoring fails before the switch, nothing changes.

The admins, their roles and their passwords are those of that time too. Somebody you disabled or whose password you changed since then can sign in again with the old one: check the **Admins** page after restoring. If no owner can sign in, run `sudo elora reset-owner <username>`.

## Restore on a new server

1. If the old server still runs, stop Elora there. Two servers with the same bots and jobs disturb each other.

   ```bash
   sudo docker stop elora-caddy-1 elora-elora-1
   ```

2. Point the domain to the new server. With a CDN in front, change the server's address in the CDN's panel instead, and leave the port as it is. That port must be reachable on the new server.
3. [Install Elora](install.md) there with the same domain. With a CDN in front, the panel does not open yet: the restore brings back the port and the certificate.
4. Unpack the copy:

   ```bash
   sudo tar -C /opt/elora/backups -xzf elora-backup.tar.gz
   ```

5. Restore it with `sudo elora restore`, as above. The passwords and settings of the old server come back too.

**Do not practise this with real data while the live server runs.** A restored server starts its bots and jobs at once: it answers your customers and changes accounts on your x-ui servers.
