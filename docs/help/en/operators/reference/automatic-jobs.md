# Automatic jobs

Work that Elora does by itself, and how often. The times are the defaults. You can change them in the file `/opt/elora/.env` on the server. Then run `sudo docker restart elora-elora-1`.

## Accounts and orders

| Work | How often | Setting |
|---|---|---|
| Deliver paid orders | Every minute | `PROCESS_PAID_ORDERS_INTERVAL`, `ENABLE_ORDER_JOBS` |
| Turn off accounts whose time or data ended, and start the reserve | Every minute | `REVIEW_ACCOUNTS_INTERVAL` |
| Put new and changed accounts on the servers | Every minute | `SYNC_ACCOUNTS_INTERVAL` |
| Turn accounts on again, change their flow and remove those of another zone on the servers | Every minute | `REVIEW_ACCOUNTS_INTERVAL` |
| Turn off the accounts of hosts and inbounds that you turned off, if it is not done yet | Every minute | `REVIEW_ACCOUNTS_INTERVAL` |
| Read the traffic from the servers | Every 10 minutes | `SYNC_ACCOUNTS_TRAFFIC_INTERVAL` |
| Delete accounts that stay off, and unused tests | Once a day, off by default | `ENABLE_REMOVE_DISABLED_ACCOUNTS`, `REMOVE_DISABLED_ACCOUNTS_LAST_DAYS` |

`ENABLE_SYNC_ACCOUNTS` turns off all of these except the first and the last. Then no account ends and no traffic is counted.

## Messages

| Work | How often | Setting |
|---|---|---|
| Send waiting messages | Every minute, 60 at a time | `ENABLE_NOTIFICATION_SEND_PENDING_JOBS` |
| Warn at 80 and 95 percent of the data | Every 10 minutes | `ENABLE_NOTIFICATION_JOBS` |
| Warn before the end date, and send **Renew early** | Every 3 hours | `ENABLE_NOTIFICATION_JOBS` |
| Send **Test to paid** and **Win back** | Every hour from 10 to 21, Tehran time | `ENABLE_NOTIFICATION_JOBS` |

## Money and invites

| Work | How often | Setting |
|---|---|---|
| Pay the invite rewards | Every hour | `CLUB_CAMPAIGN_RUN_CRON` |
| Remind you of top-ups that waited more than 3 hours | Every 6 hours | none |
| Forget top-ups that the customer left halfway | Every 5 minutes | none |
| Compare each balance with its transactions | Once a day, at 6:00 UTC (9:30 in Tehran) | none |

An invite reward is counted in points. One point is 1,000 Toman by default (`CLUB_SCORE_PRICE`).

## Activity log

| Work | How often | Setting |
|---|---|---|
| Delete old entries of the [Activity Log](activity-log.md) | Once a day, at 3:30 in Tehran | The **Activity Log** tab of **Settings** |

## Rules and limits

- The work runs inside the panel. When the panel is stopped, nothing is delivered, ended or sent. After a start it goes on where it was.
- A restart begins the waiting times again. If you restart every few hours, the slow jobs may never run.
- A server that does not answer is tried again in the next round. Only for turning off a host or an inbound does Elora wait longer after each try, up to an hour.
- When Elora puts accounts on the servers, it also reads the inbounds of each server, and the address of the node for an inbound on a 3x-ui node. Links that follow x-ui get the new values then. While an inbound is missing in 3x-ui, or has another type there, Elora leaves its customers alone.
- `GLOBAL_TRAFFIC_RATIO` multiplies the traffic that is counted. With 1, the default, customers pay for exactly what they use.
- Before Elora deletes an account that stays off, it warns the customer. Tests are deleted without a warning.

## If a job does not run

1. Read the messages of Elora with `sudo elora logs elora | grep "are disabled"` on the server. A job that is turned off writes a line with the word "disabled" when the panel starts. Only the job that sends waiting messages writes no such line, so check `ENABLE_NOTIFICATION_SEND_PENDING_JOBS` yourself. Lines from earlier starts stay in the list, so only those of the last start count.
2. Check the setting in `/opt/elora/.env`, and restart with the command at the top of this page.
3. If orders stay **Paid**, check first that their zones have room.

## Related pages

- [Life of an account](../concepts/life-of-an-account.md)
- [Auto Messages](auto-messages.md)
- [Set up Invite Friends](../how-to/set-up-invite-friends.md)
- [Admin commands and notices](admin-and-payment-bots.md)
