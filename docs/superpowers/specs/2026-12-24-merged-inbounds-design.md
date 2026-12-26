# Merged inbounds and host setup: design

Date: 2026-12-24. Status: approved by the owner; phase 1 is planned. Checked against 3x-ui v3.13.0.

Marks: **[owner]** = decided by the owner. **[call]** = my proposal, open to correction.

## Why

Admins type the same connection settings twice (Inbound, then Inbound Config), and copy them by hand from x-ui. When x-ui changes, customers' links go wrong until someone notices. After this work, Elora reads the settings from x-ui, and an admin only picks inbounds and names them.

## Goals

1. Adding a host shows its x-ui inbounds. The admin ticks the ones to use: one, several or all. One host holds any number of inbounds. **[owner]**
2. Inbound and Inbound Config become one entity and one page. **[owner]**
3. Only the name is typed. Everything else follows x-ui unless a link overrides it. **[owner]**
4. A change in x-ui reaches customers' links within about a minute.
5. Subscription links keep working while a host is down, and during the upgrade. **[owner]**
6. Every inbound type that x-ui can create is supported. **[owner]**
7. Elora saves only the parameters that a subscription link needs, and nothing more. **[owner]**
8. The host form and the connection test are redesigned. **[owner]**
9. The host is the parent of its inbounds: turning it off turns all of them off. **[owner]**

**Non-goals:** creating or editing inbounds in x-ui from Elora; reading x-ui's own "Hosts" or external proxy entries; new subscription formats (Clash, sing-box JSON); custom link order; the unused `X-UI-FRANZKAFKAYU` host type.

**It has failed if:** a customer's link changes without an admin's action at the upgrade; accounts are deleted and created again in a loop; traffic goes uncounted; a server key or panel password reaches a browser or a log.

## What is wrong today

| ID | Finding |
|---|---|
| H-01 | Inbound's address, SNI, request host, path, port, domain, security and develop never reach a link. Links use the config's own copy, plus the inbound's flow and on/off state. |
| H-02 | Every link is written as `vless://`, whatever the type. VMess, Trojan and Shadowsocks links cannot work. |
| H-03 | gRPC links have no `serviceName`. `splithttp` is called `xhttp` in x-ui now. Missing: VLESS encryption, ECH, post-quantum REALITY, most fingerprints, KCP and XHTTP options. |
| H-04 | Turning off or removing an inbound, or turning off or deleting a host, leaves its accounts working on the server with nobody counting their traffic. |
| H-05 | The connection test only signs in, and only for a saved host. A wrong path, wrong password and closed port look much the same. |
| H-06 | Host passwords are returned to the browser by the host, inbound and config endpoints. |
| H-07 | "Master" only means HTTPS. The IP is required and unique, but used to connect only when the domain is empty, which the form does not allow. Copying a host invents a random IP and domain and leaves out its configs. |
| H-08 | The zone filter on the Hosts page does nothing: the backend ignores it. |
| H-09 | The cleanup job deletes a client whose key is not in UUID format (a different UUID is updated). A type that needs another key format would be deleted and created again every minute. |

## Approaches

1. **Elora saves the settings and writes the links. [owner: chosen]** Links work while a host is down, new customers get them at once, and overrides are simple. We must write each link format, and a new x-ui type needs an Elora update.
2. **x-ui writes the links and Elora swaps in the customer's ID.** Less code. But overrides mean taking links apart, an inbound without customers has no pattern, some types have a different key per customer, and an x-ui update could change links unnoticed.

Asking x-ui on every subscription request was ruled out: links would fail with the host. For where alternate addresses live, the owner chose Elora over x-ui's own "Hosts" page.

## The merged entity

### Inbound

A host has any number of inbounds. One row per x-ui inbound on a host; `(host_id, key)` stays unique, so the same x-ui inbound cannot be added twice, and existing ids stay.

An inbound is active only when both its own switch and its host's are on.

| Field | Source |
|---|---|
| Name (`remark`) | Typed by the admin, pre-filled from x-ui. Never sent to x-ui. **[call]** |
| Flow | Chosen in Elora, shown only when the inbound supports it. **[call]** x-ui stores flow per customer, so there is nothing to read. New inbounds get `xtls-rprx-vision` for VLESS on TCP with TLS or REALITY, otherwise none. Existing values stay. See "Changing the flow". |
| On/off (`enable`) | "Accounts on this inbound" |
| Saved x-ui settings | Read-only JSON, plus missing-since time |

### Changing the flow

Today an edited flow changes the links but not the customers already on the server, so their connection can break. After an edit, the cleanup job updates the flow of Elora's accounts on that inbound until all match, then stops comparing. Clearing the flow sends an explicit empty value; leaving it out would keep the old one on the server. It compares only after an edit, so the upgrade itself changes nobody. The form warns that connections may drop for a few minutes. **[call]** A link that follows x-ui leaves the flow out when the inbound's settings do not support it.

### Links

Each inbound has any number of links. A new inbound starts with one, all blank.

- Fields: name, address, port, security, SNI, request host, path, fingerprint, ALPN, shown (`enable`), test only (`develop`). **Blank means follow x-ui**; a blank name uses the inbound's name.
- The form shows only the fields that the inbound's type uses. WireGuard, AmneziaWG, MTProto, HTTP and Mixed have only name, address and port.
- Network, public key, short ID and SpiderX can also hold a value, because existing configs have them. The form shows them only when set.
- A blank field cannot mean "force this empty". Fingerprint has an explicit "none". **[call]**
- `domain` is kept as "Search label": it never reaches a link, but `/sub/...?q=` searches it. **[call]**
- Order stays by name, as today: the link's name, or the inbound's when blank. The database does the sorting, because another method could order names differently.
- `?q=` searches the values a customer gets, so a blank address, SNI or host matches through x-ui's value.

A link is shown when the link, its inbound and its host are all on, and it is not test only (unless `?develop=true`). Hiding a link never stops accounts or traffic counting.

### Old-style links

- Every existing config becomes a link marked `pinned`, with all its values. Pinned links are written by today's function, so the text is byte-for-byte the same. They ignore x-ui.
- A pinned link can still be edited, copied, hidden and deleted. It stays pinned.
- **Switch to x-ui** (one link, or all on a host): values equal to x-ui's become blank, different ones stay as overrides. The admin sees the old and new link side by side and confirms.
- The page marks pinned links whose type is not VLESS: they do not work today (H-02) and should be switched first.
- Configs with no inbound are never sent to customers today. They are not copied; the migration logs how many.

## Reading x-ui

- `sync_new_accounts` already downloads each enabled inbound every `SYNC_ACCOUNTS_INTERVAL` (60 seconds). The same reply now also refreshes the saved settings, so there are no extra requests, except one small list request when a host has inbounds on x-ui nodes or WireGuard inbounds (it holds the node address and the WireGuard public key). It writes only when something changed.
- A **Refresh** button on a host, the connection check and saving the host refresh at once.
- Failure to reach a host, sign in or read the reply keeps the last good copy.
- If one inbound cannot be read while the host answers, read the inbound list. Only a successful list without that id marks it missing.

| In x-ui | Links that follow x-ui | Panel |
|---|---|---|
| Settings changed | New values on the next refresh | - |
| Inbound turned off | Hidden; back by itself when turned on **[call]** | "Off in x-ui" |
| Inbound missing | Last good copy stays **[call]** | Red mark; the admin decides |
| Same id, other protocol | Last good copy stays, not updated | Same as missing |
| Host unreachable | Last good copy stays | "Not reached since ..." |

While an inbound is missing or has another protocol, the jobs do not add, change or delete accounts on it, so a reused id never gets the wrong accounts. To accept a new protocol, the admin removes the inbound and ticks it again.

The first successful read takes over x-ui's protocol, even where it differs from the type typed by hand today. That difference is only shown as a note. "Other protocol" always compares with an earlier saved x-ui copy, so the upgrade itself cannot pause a working inbound.

Nothing is ever removed from Elora automatically.

### Parameters saved per type

This is the complete list. A value that is not in these tables is dropped before saving. Saved values are only those that end up in a link, plus three that decide whether and how to write one: type, on/off in x-ui, and "listens only on the server itself".

**Every type with a link:** address, port.

| Type | Own parameters | Transport | Security |
|---|---|---|---|
| VLESS | `encryption`; flow (chosen in Elora) | yes | none, TLS, REALITY |
| VMess | - | yes | none, TLS, REALITY |
| Trojan | flow (chosen in Elora) | yes | none, TLS, REALITY |
| Shadowsocks | method; server password only for 2022 methods | yes | none, TLS |
| Hysteria 1 and 2 | version; obfuscation type, password and packet size; port-hopping range | - | TLS |
| TUIC | congestion control, UDP relay mode, SNI, ALPN | - | - |
| MASQUE | path | `finalmask` only | TLS |
| WireGuard | server public key, MTU, DNS | `finalmask` only | - |
| AmneziaWG | server public key, MTU, both DNS, client allowed IPs, Jc, Jmin, Jmax, S1-S4, H1-H4, I1-I5, header protection key, content padding, rekey after, rekey timeout, reject after, keepalive timeout, max handshake attempts, random trailers, disable cookies | - | - |
| MTProto | FakeTLS domain | - | - |
| HTTP, Mixed | sign-in on/off, first account's user and password | - | - |
| Tunnel, TUN | none: these have no customers and no link | - | - |

| Transport | Parameters |
|---|---|
| TCP | header type, and for HTTP: path, host |
| WebSocket, HTTPUpgrade | path, host |
| gRPC | service name, authority, multi mode |
| KCP | header type, seed, MTU, TTI |
| XHTTP | path, host, mode, and the `extra` values x-ui shares: padding, session, sequence and uplink options, post size and interval, chunk size, no-gRPC header, `xmux`, `downloadSettings`, headers except host. Values equal to Xray's defaults are left out, as x-ui does |
| All of these | `finalmask`, without the server-only parts (`filter`, `proxy-protocol`, the player list of `xmc`) |

| Security | Parameters |
|---|---|
| TLS | SNI, ALPN, fingerprint, ECH list, pinned certificates, certificate name to verify, cipher suites |
| REALITY | first server name, public key, first short ID, fingerprint, SpiderX, `mldsa65Verify` |

**Never saved, returned or logged:** any server private key (REALITY, WireGuard, AmneziaWG, TUIC), `mldsa65Seed`, TLS keys and certificates, VLESS `decryption`, customers, sniffing, listen address, traffic limits, subnets.

x-ui itself makes no link for the `xdrive` transport or for Shadowsocks with REALITY. Elora shows such inbounds with the reason, and no link. The same rule covers a type or transport that a later x-ui version adds: it is listed by name with "no link yet" and never breaks the page or a subscription.

The type is stored as text with the saved settings, and jobs and links read it there. The old type column is only used until the first read, and as a filler. Networks, fingerprints and security are also stored as text, not database enums: an unknown new value must not break reading. When old enum values are converted, the stored *names* differ from the values (`default` means `tls` for security, `none` for fingerprint, `vless` for type).

### Address of a link

The first that exists:

1. The link's own address.
2. What x-ui advertises, in the order of its share strategy: custom address, node address, public listen address.
3. The host's new "Address for customer links".
4. The host's panel address.

An inbound that listens only on the server itself (loopback or socket, for example behind a CDN tunnel or a fallback) has no usable default. Its first link is created hidden, and cannot be shown until it has an address and port.

## Writing links

- 3x-ui v3.13.0 (`internal/sub/service.go`) is the reference for each format. Tests hold fixed examples per type and transport.
- Where x-ui picks a REALITY server name or short ID at random, Elora takes the first, so a customer's link is stable.
- Every value is encoded, and control characters are refused: one bad value must not add a line to a subscription.
- One broken link is left out and logged by its id, without its content. The others are still sent.
- `plain`, `resolve`, `develop`, `address`, `q`, `info`, `size`, the headers, the status row and the browser page work as today.

### Customer keys

Each key comes from the account's UUID, so replacing a subscription link replaces every key. The one new value saved per customer is the tunnel address that x-ui assigns for WireGuard and AmneziaWG.

| Type | Key on the server | Link |
|---|---|---|
| VLESS, VMess | UUID | `vless://`, `vmess://` |
| Trojan, Shadowsocks | Password = UUID, as today | `trojan://`, `ss://` |
| Shadowsocks 2022 | SHA-256 of the UUID text, cut to the key length (16 or 32 bytes), in base64 | `ss://` |
| Hysteria 1 and 2 | Auth = UUID | `hysteria://`, `hysteria2://` |
| TUIC | ID and password = UUID. An old account whose ID is not a real UUID is skipped, with a warning on the inbound | `tuic://` |
| MASQUE | Password = UUID; the user is the account's name on the server | `masque://` |
| MTProto | FakeTLS secret from the SHA-256 of the UUID text and the inbound's domain | `tg://proxy`, which has no place for a name |
| WireGuard, AmneziaWG | Private key from the SHA-256 of the UUID text with a fixed label; x-ui works out the public key and assigns the address | `wireguard://`, `vpn://` |
| HTTP, Mixed | The inbound's own shared account | `http://`, `socks5://` |
| Tunnel, TUN | None | None |

- **WireGuard and AmneziaWG:** x-ui chooses the customer's address, so the sync job reads it back from the reply it already downloads and saves it per account and inbound. The link appears for a new customer on the next run, about a minute later. The server's public key comes from x-ui's inbound options, so this needs an x-ui version that offers it.
- **HTTP and Mixed:** x-ui has no customers on these types, only accounts shared by everyone. Elora therefore cannot count traffic per customer or cut off an expired one. Their link is created hidden, and showing it asks for confirmation with this warning. The link is left out for a customer whose service is off or has ended, but someone who already saved it can go on using it. The jobs skip these inbounds. **[call]**
- **Tunnel and TUN:** can be added and are listed with their state, but have nothing to put in a subscription. The jobs skip them.
- **Apps:** not every VPN app reads every link type, and apps normally skip lines they do not know. The form says which types usually need their own app: MTProto (Telegram), WireGuard and AmneziaWG. An admin can hide the link.

The cleanup job changes with this (H-09): it finds the account by email and zone, then compares the key with the one expected for that type. A different key is updated. Only an unknown email or a wrong zone is deleted. A masked or absent key changes nothing.

## Host form

```
New host
 1 Connection
   Name [Germany 1      ]   Zone [Germany v]
   Panel address [panel.example.com]  Port [2053]  [x] Use HTTPS
   Panel path [/panel/api]
   Sign in with (o) Username and password  ( ) API token
   Username [admin]   Password [........]
   [Connect]
     ok    Address found
     ok    Port open, 41 ms
     warn  Certificate expires in 6 days
     ok    Signed in, x-ui 3.13.0, Xray running
     ok    5 inbounds found

 2 Inbounds                       [x] Select all    3 of 5 selected
   [x] VLESS  ws   TLS      443    Name [Germany fast ]
   [x] VLESS  tcp  REALITY  8443   Name [Germany direct] Flow [vision v]
   [ ] Trojan tcp  TLS      2087   Name [             ]
   [x] WireGuard            51820  Name [Germany WG   ]

   1,240 active accounts in zone Germany will be created on
   3 inbounds within about a minute.

 3 Options
   Address for customer links [blank = panel address]   IP [optional]
   [x] Host is on
                                        [Cancel]  [Save]
```

- Steps 1 and 2 are one form on one screen, usable on a phone. Edit shows the same form, with the saved inbounds ticked.
- "Panel address" accepts a domain or an IP address. "Master" is relabelled "Use HTTPS"; the API field name stays.
- API token sign-in uses the existing marker (`username` = `api_token`), now with a proper control.
- **The password is write-only.** Responses say only whether one is saved. Blank on edit keeps it. The jobs and the x-ui client get the credentials through a separate internal object, not the API response they use today. The existing form follows these rules from phase 1.
- **A new address, port or path, or turning HTTPS off, needs the password again**, for saving and for testing. Otherwise a stolen admin session could send the saved password to another server. **[call]**
- Saving stores the host and its inbounds together or not at all. The backend reads the settings from x-ui itself; it does not trust the browser's copy.
- A host that cannot be reached can still be edited and turned off. Only ticking new inbounds needs a connection.
- Changing the zone warns that accounts of the old zone are removed from the server and those of the new zone are created.
- **Copy** opens a new form with the settings filled in, but address and password empty and the host off. After Connect, inbounds with the same id, type and port are ticked, with their names, flow and links. It no longer invents an address (H-07).

### Turning off and removing (H-04)

- **Hide link:** customers no longer see it. Accounts and counting go on.
- **Turn off an inbound:** its links hide at once. Elora then disables its accounts on the server and counts the last traffic. If the server cannot be reached, the inbound shows "Turning off" and the jobs try again until it is done. Turning it on lets the cleanup job enable the accounts again. **[call]** Today they keep working uncounted.
- **Inbounds already off at the upgrade** are left alone, so nobody is cut off unexpectedly. The page marks them "Off, accounts may still work on the server" with a button to disable them there. **[call]**
- **Remove an inbound (or untick it), or delete a host:** disable Elora's accounts on the server, count the last traffic, delete the accounts, then remove the rows (including old config rows that point to them). Clients not made by Elora are never touched.
- If the server cannot be reached, nothing is removed. The admin gets a second choice, "Remove from Elora only", which says that accounts stay on the server.
- **Turn off a host:** it does to all its inbounds what turning off one inbound does. **[owner]** Links hide at once, Elora disables its accounts on every inbound of that host, then counts the last traffic. **[call]** on the details:
  - Each inbound keeps its own switch. Turning the host on brings back only the inbounds that were on before.
  - The form first says how many inbounds and accounts are affected. The Inbounds page shows "Off: host is off" for them.
  - If the server cannot be reached, the host is off in Elora at once and shows "Turning off". The jobs try again at growing intervals, so a dead server does not slow down the others. "Stop trying" ends this for a server that is gone, and says that accounts may still work there.
  - Hosts already off at the upgrade are left alone and marked, like inbounds.
  - Deleting a host that is off still cleans up its server first.

## Connection check

One check serves the form (unsaved values) and the Hosts page (saved host). It stops at the first failure that makes the rest pointless; the rest show as skipped.

| Step | Fails or warns when | Message tells the admin |
|---|---|---|
| Address | Name not found | Check the address |
| Port | Refused or timed out | Which one; firewall or wrong port |
| HTTPS | Warns: expired, soon expiring, untrusted, other name. Fails: no TLS on the port | Turn HTTPS off, or renew |
| Path | Not an x-ui answer | Check the panel path |
| Sign-in | Rejected; two-factor code wanted | Wrong password, or use an API token |
| Version | Too old for the calls Elora uses | Version found and needed |
| Xray | Warns: not running | - |
| Inbounds | Warns: a selected one is missing or off | Names |
| Customer addresses | Warns: address and port of a shown link do not answer | Which link |

- The last step runs from Elora's server, so the text says that it does not prove customers can connect. UDP types (Hysteria, TUIC, MASQUE, WireGuard, AmneziaWG, KCP) show "not checked".
- Each step has a short time limit, and the whole check ends within 30 seconds.
- Messages never contain the password, token or x-ui's raw reply.
- The Hosts page shows the last contact ("1 min ago", "Not reached since 14:05") from the sync job, and gets a working zone filter (H-08).

## Inbounds page

- One page replaces both. The old address `/inbounds/configs` opens it.
- A row shows name, host, type, network, security, port, accounts on/off, x-ui state and its links. Opening it shows each link with its overrides and a copy of the final link for a sample ID.
- Kept: search, filters by host and status, sort by name and dates, copy a link, "delete all clients", editing. Sorting by address, SNI and request host goes: those now belong to links. **[call]**

## Data and upgrade

- Additive migration: new table `inbound_link`, filled from `inbound_config`; in phase 6 a small table with the tunnel address per account and inbound; new nullable columns on `inbound` (saved settings, missing-since, unfinished turn-off or flow change) and `host` (address for customer links, last contact, last error, unfinished turn-off). A host with an empty domain gets its IP as panel address.
- The IP becomes optional in the form. Until phase 7 the old column gets the panel address as a filler when it is blank, because the previous version cannot read an empty one.
- The old table and columns stay until the last phase. Up to phase 4, going back to the previous version works without a database change; only edits made after the upgrade are lost. New rows must therefore still fill the old required columns. From phase 5, inbounds of the new types must be removed first, because the previous version would treat them as VLESS.
- `/api/inbound-configs` goes in the same release as the merged page, so nothing can write to the old table unnoticed.
- Refreshing must not change `modified_at`.
- **Proof that links did not change:** a read-only script makes a fingerprint of `/sub` output per zone, with each option, without printing links. It ships in phase 1, so it can run on the old version and again after the upgrade.

## Phases

Each phase is its own pull request, can be released alone, and gets a security review.

| Phase | Contents | Done when |
|---|---|---|
| 1. Safe reading and a real test | Read inbounds from x-ui, the allow list, the connection check and its dialog, write-only password, zone filter, fingerprint script | Every check step has a test for success and failure. No response contains a password or server key, and the jobs still sign in |
| 2. One entity | Migration, merged page, pinned links, refresh in the sync job, pause for missing or changed inbounds, last contact. Adding stays manual as today: an inbound by its x-ui id, and links with all values (pinned) | `/sub` output is byte-for-byte the same for every option. Refresh, unreachable, missing and off are tested |
| 3. Correct links | Blank link fields, new writer for VLESS, VMess, Trojan and Shadowsocks with all transports, "Switch to x-ui" with preview | Fixed examples match x-ui's format per type and transport. Nothing changes until an admin switches |
| 4. New host form | Picker (replaces adding by id), saving in one step, copy, turn off and remove with server cleanup, flow changes | Add (several inbounds at once), edit, copy, unreachable, turn off and remove are tested, on desktop and phone widths. Host off and on again: every inbound goes off, and only those that were on come back |
| 5. More types with a customer key | Shadowsocks 2022, Hysteria 1 and 2, TUIC, MASQUE, MTProto; keys and cleanup job | Two runs of the jobs in a row change nothing for every type. A replaced subscription link still updates |
| 6. Tunnels and shared types | WireGuard and AmneziaWG with saved addresses; HTTP, Mixed, Tunnel, TUN | All 14 x-ui types can be added. For each, a test checks the link against x-ui's format and that nothing outside the parameter tables is saved |
| 7. Clean up and live checks | Drop the old table and columns, at least one release after phase 2. Live check on a real host | The owner confirms one link per used type connects |

Until its phase is released, the picker lists a type as "coming later" and it cannot be ticked.

Phase 7 drops data, so it needs the owner's go-ahead and a backup first. If pinned links remain then, their writer stays.

## Left to the builder

File layout, names in code, the exact oldest x-ui version (from the calls used), time limits per step, and component choice within the panel's existing building blocks.

## Not checked

- Production data: how many configs per inbound, which types are used, and whether accounts exist whose ID is not a real UUID.
- The x-ui versions on the owner's servers. Elora already needs v3's client API; a newer type appears only if the server offers it.
- Whether Xray allows several customers on Shadowsocks 2022 ChaCha. Phase 5 verifies it; if not, that method is treated like HTTP and Mixed, with one shared key.
- Which customer apps read `masque://`, `vpn://` and `tuic://` from a subscription; the live check covers the types the owner uses.
