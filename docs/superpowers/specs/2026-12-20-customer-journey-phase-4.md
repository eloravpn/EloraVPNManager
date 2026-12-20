# Customer journey phase 4: design

Date: 2026-12-20. Status: built, not merged into `main`, not tested live. Parent: [customer journey review](2026-12-19-customer-journey-review.md).

Marks: **[owner]** = decided by the owner. **[call]** = my proposal, open to correction.

## Decisions [owner]

1. No online payment. B-09 is dropped.
2. Customers may replace their own subscription link, with no limit.
3. A banned customer cannot order, and all their services are disabled with a standard note.
4. Removing the ban turns the services it disabled back on. Time keeps running during the ban.
5. Paid orders stay on hold during a ban. No automatic refund.
6. A reserve cannot be started early. Customers can only cancel it.

## 4A. Bans and reserves

### X-05 Banned customers

- New column `account.disabled_by_ban` (boolean, not null, server default false) in a new Alembic revision after `f1a4b7c9d2e3`.
- `review_accounts` is the one place that applies and lifts a ban:
  - Customer banned and service on: turn it off and set the mark. After the pass, send the note once per customer, not once per service.
  - Customer not banned and mark set: clear the mark and turn the service on, before the expiry checks. A service that ran out meanwhile then ends with the usual message.
  - A failure on one service does not stop the others.
- This also covers customers banned before the release, and a service an admin turns on by hand during a ban.
- `process_paid_orders` skips banned customers, and any service whose mark is still set. Otherwise a reserve would start during the ban, or be used up right after it.
- `remove_disabled_accounts` and `remove_unused_test_accounts` skip banned customers: disabled does not mean removed. **[call]**
- `create_order` refuses a banned customer, for the bot, the free test and the panel. The panel gets a clear 4xx. **[call]**
- `submit_topup` refuses too, so nobody pays for a balance they cannot use. **[call]** A receipt sent before the ban is still decided by the admin, and an approval still credits the balance.
- In the bot, the shared access check (`IsSubscribedUser`) shows the note and stops, for messages and buttons. The support button and its reply still work. The checks in the services above stay, because not every handler uses the access check.
- `user.enable` keeps its current meaning. Only `banned` changes.

Done when tests show: ban, hold, unban and restore; a service an admin had disabled before the ban stays off; a reserve is untouched through ban and unban; one note for a customer with three services; order, free test, renewal from an old button and top-up are all refused.

### S-10 Cancel a reserve

- The service details show "cancel reserve" when the service has a paid reserve. A confirmation shows the plan and the amount that returns to the balance.
- It uses `cancel_paid_order` as it is. The order must belong to the customer and be the reserve of that service; both are checked again at the confirmation.
- Allowed only while the current service is on. Once it has ended, the order job may already be starting the reserve, so the bot says it is about to start.
- A service changed within the last minute counts as "about to start": the order job turns the service on just before it completes the order.
- A second tap refunds nothing more. The customer gets one message.
- A discount code used on the order is treated as it is today when an admin cancels.

## 4B. Links, page and PDF

### S-09 Replace the subscription link

- The service details get "replace link". A confirmation says that the old link stops working and every device needs the new one.
- Read the service again, check its owner, save a new UUID, then send the new link and QR code.
- **Keep the usage.** `clean_up_inbounds` deletes a client whose UUID is unknown, with its uncounted traffic. Change it: when the email belongs to a service in the same zone and only the UUID differs, call `update_client` with the stored UUID and the service's real on/off state. If that fails, log it and try again on the next run; do not delete.
- The change reaches the servers with the next cleanup run (60 seconds by default), so the bot says it takes a few minutes. No server calls from the bot's handler. **[call]**
- The button is hidden for a disabled service. No limit on use; the confirmation only stops a double tap.
- `process_paid_orders` copies the UUID from a row it read earlier: refresh the account first, so a renewal cannot bring the old link back.

Done when tests show: a changed UUID leads to an update and never a delete; an unknown email or wrong zone is still deleted; a disabled service stays disabled; another customer's service is refused.

### S-11 Page behind the link ([issue 65](https://github.com/eloravpn/EloraVPNManager/issues/65))

- `/sub/{uuid}` returns a page only when the `Accept` header contains `text/html`, the user agent is a browser, the request sets no option, and `supports_subscription_headers` does not recognise the app. Every other request gets exactly today's content. Both answers tell caches not to store or mix them.
- The page shows the service name, on/off, time left, traffic used and total, a QR code, a copy button and the support link. Persian, right to left, readable on a phone.
- The service name is typed by the customer: escape it. No outside files or fonts. Send `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex` and a content security policy.
- No customer name, phone, Telegram ID or balance on the page.

### T-12 PDF receipts

- Accept `application/pdf` documents, and say so in the prompts.
- Add `send_document` to the messenger. The admin card chooses by the file's first bytes (`%PDF-`), not by its declared type, so no migration is needed.
- Refuse files over 10 MB, images included, before downloading, with a clear message. **[call]** A file called PDF whose bytes are not is refused too.

## Building

- 4A first, then 4B: both change the service details in `src/telegram/user/user_handlers.py`.
- This phase is based on [PR 127](https://github.com/eloravpn/EloraVPNManager/pull/127), which must be merged first.
- Both parts get a security review before merge.

## Live checks for the final phase

Use a test customer with a temporary service.

- Ban: the service stops and one note arrives; ordering and top-up are refused. Unban: the service works again.
- Cancel a reserve: the balance returns once, with one message.
- Replace a link: the old one stops, the new one works, and the used traffic stays the same. This also confirms that the server accepts a changed client ID, which tests cannot show.
- Open the link in a browser, then in each VPN app you support.
- Send a PDF receipt: the admin gets the file and the approve buttons.

Before the release, look at the customers already marked as banned in the panel: their services will be turned off.
