# Update and roll back

For servers that run Elora in Docker. Read "Before you update" in the [release notes](https://github.com/NaderJafari/EloraVPNManager/releases) first.

## Update

```bash
sudo elora update
```

This installs the latest release. For a certain version: `sudo elora update v1.28.0`. Going to an older version this way is refused.

What happens:

1. The new version is downloaded while the old one still runs.
2. Elora goes offline, for customers and for the bot.
3. The database and settings are backed up.
4. The database is prepared for the new version.
5. The new version starts without bots, jobs and customers, and is checked.
6. It starts normally.

The update goes on if your connection drops. Look at the result with `sudo elora status`, and at the details in `/opt/elora/last-run.log`.

## If it fails

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | The new version is running | Nothing |
| 10 | Refused. Nothing was changed | Read the message, solve it, try again |
| 20 | The new version did not work. The old one is running again, with the same data | Read `/opt/elora/last-run.log` and report the problem |
| 30 | You have to decide | See below |

**Exit code 30** has two possible causes. The message says which.

- **Customers can already reach the new version, but it does not work properly.** The old version was not brought back, because new orders may exist. First look at `sudo elora logs`. If you cannot solve it, go back with the command in the message.
- **The old version did not start again.** Elora is offline. The message has the command to try again.

If the server itself restarted during an update, Elora can stay offline. Run `sudo elora update` again. Either it continues with the update, or it prints the command to go back.

## Go back to the version before

Every update prints the folder of the backup it made.

```bash
sudo ls /opt/elora/backups
sudo elora restore /opt/elora/backups/<folder>
```

**Going back removes everything that was added since that backup: orders, payments, customers and accounts.** Accounts that were created on x-ui servers in the meantime stay there, but Elora no longer knows them. The present state is backed up first, so you can return to it the same way.

Admins and their passwords also go back to that time. A version from before separate admins uses the login in `/opt/elora/.env` again, so keep `SUDO_USERNAME` and `SUDO_PASSWORD` there until you know that the new version works.

## Disk space

An update needs free space for two copies of the database and 2 GB. If it refuses, remove images of old versions. This does not touch your data, but going back to one of those versions downloads it again.

```bash
sudo docker image prune --all
```

A failed update also keeps its backup. Only successful updates and `elora backup` delete old ones.

## Let GitHub update the server

Only for the owner of this repository: the approval of a release can also update one server. See [Releases](../development.md#releases).
