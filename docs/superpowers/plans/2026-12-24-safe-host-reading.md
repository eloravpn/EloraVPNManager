# Safe reading and a real connection test (phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Host passwords no longer reach the browser, an admin sees exactly why a host does not connect, and Elora can read any x-ui inbound while keeping only what a link needs.

**Architecture:** Credentials move to an internal `HostConnection`; API responses lose the password. A new `src/hosts/check.py` runs the connection check in steps. A pure function in `src/inbounds/remote.py` reduces an x-ui inbound to the allow list; phase 2 will store its result. No customer link, job rule or database column changes in this phase.

**Tech Stack:** FastAPI 0.95, Pydantic v1, SQLAlchemy 2.0, `requests`; React 18, MUI 5, Formik. No new dependency.

**Spec:** [Merged inbounds and host setup](../specs/2026-12-24-merged-inbounds-design.md), phase 1. Fixes H-05, H-06, H-08.

## Global Constraints

- Python 3.9 (no `match`, no `X | Y` at runtime), Pydantic v1 (`.dict()`, `class Config`, `orm_mode`).
- Tests use in-memory SQLite with only the needed tables: never `Base.metadata.create_all()` without `tables=`.
- "Messages never contain the password, token or x-ui's raw reply."
- "Each step has a short time limit, and the whole check ends within 30 seconds."
- Never saved, returned or logged: any server private key, `mldsa65Seed`, TLS keys and certificates, VLESS `decryption`, customers.
- Oldest supported x-ui: **3.5.0**. The jobs call `/clients/bulkEnable` and `/clients/bulkDisable`, which 3.4.0 does not have.
- Panel text is English and left to right. Backend and panel ship together.
- The repository is public: no real host names, addresses or figures in code, tests or commits.
- Backend commands use the main checkout's environment, `../../../.venv/Scripts/python`. In `panel/`, run `yarn install --frozen-lockfile` once; this worktree has no `node_modules`.

## Review Focus

1. **A saved host edited without touching the password** (rename, turn off) keeps working: the jobs sign in with the old password. Test in Task 1.
2. **HTTPS off on a port that speaks HTTPS**, the most common wrong setting, is named as such, not "wrong password". Test in Task 3.
3. **An x-ui reply of an unexpected shape** (settings as text, `null`, a list) is reported for that inbound and does not stop the others. Test in Task 2.
4. **A server that accepts the connection and then never answers** ends the check in time and marks the rest as skipped. Test in Task 3.
5. **A self-signed certificate** warns but does not block, as long as `X_UI_VERIFY_SSL` is off, because hosts work that way today. Test in Task 3.

## File Structure

| File | Responsibility |
|---|---|
| `src/hosts/schemas.py` | Adds `HostConnection`; password leaves `HostResponse` |
| `src/hosts/service.py` | Keeps or replaces the password; zone filter |
| `src/inbounds/remote.py` (new) | x-ui inbound to allow-listed parameters. Pure, no network |
| `src/hosts/check.py` (new) | The connection check |
| `src/middleware/x_ui.py` | Takes `HostConnection`; list, status, timeout, error kind |
| `src/middleware/router.py` | Check endpoints |
| `scripts/subscription_fingerprint.py` (new) | Proof that links did not change |
| `panel/src/pages/hosts/check/index.js` (new) | Result dialog, used by the list and the form |

---

### Task 1: Write-only host password

**Files:**
- Modify: `src/hosts/schemas.py`, `src/hosts/models.py`, `src/hosts/service.py`, `src/hosts/router.py`, `src/middleware/x_ui.py`, `src/middleware/router.py`, `src/jobs/account_jobs.py`, `panel/src/pages/hosts/add_edit/AddEdit.js`
- Test: `tests/test_hosts.py` (new), `tests/test_x_ui_api.py`, `panel/src/pages/hosts/hosts.test.js` (new)

**Interfaces:**
- Produces, in `src/hosts/schemas.py`:
  - `class HostConnection(BaseModel)`, `orm_mode`: `id: Optional[int]`, `name: str = ""`, `domain: str = ""`, `ip: str = ""`, `port: int`, `username: str = ""`, `password: str = ""`, `api_path: str = ""`, `master: bool = False`, `type: HostType = HostType.x_ui_sanaei`. A `None` from the database becomes `""` for the text fields. Its `repr` must not show the password (`Field(repr=False)`).
  - `HostResponse`: no `password`; new `has_password: bool`.
  - `HostModify.password: Optional[str] = None`. `HostCreate.password: str` stays.
- Produces, in `src/hosts/service.py`:
  - `class PasswordRequired(ValueError)`
  - `connection_moved(db_host: Host, modify) -> bool`
  - `update_host(...)` raises `PasswordRequired` before changing anything.
- `XUI(host: HostConnection, ...)`, `MHSANAEI(host: HostConnection, ...)`.

- [ ] **Step 1: Write the failing backend tests** in `tests/test_hosts.py`, on SQLite with `Host.__table__` and `HostZone.__table__`

```python
def test_responses_never_hold_the_password(self):
    body = HostResponse.from_orm(self.host).json()
    self.assertNotIn("s3cret", body)
    self.assertNotIn('"password"', body)
    self.assertTrue(HostResponse.from_orm(self.host).has_password)

def test_connection_holds_the_password_but_does_not_print_it(self):
    conn = HostConnection.from_orm(self.host)
    self.assertEqual(conn.password, "s3cret")
    self.assertNotIn("s3cret", repr(conn))

def test_blank_password_keeps_the_saved_one(self):
    for blank in (None, ""):
        update_host(self.db, self.host, self.modify(name="New", enable=False, password=blank))
        self.assertEqual(self.host.password, "s3cret")

def test_moving_the_connection_needs_the_password(self):
    for change in ({"domain": "other.example.com"}, {"port": 2054},
                   {"api_path": "/x/panel/api"}, {"master": False}):
        with self.subTest(change), self.assertRaises(PasswordRequired):
            update_host(self.db, self.host, self.modify(password="", **change))
        self.db.refresh(self.host)
        self.assertEqual(self.host.domain, "panel.example.com")

def test_harmless_changes_do_not_need_it(self):
    # host starts with api_path "/s/panel/api" and master=True
    self.assertFalse(connection_moved(self.host, self.modify(api_path="/s/panel/api/")))
    self.assertFalse(connection_moved(self.host, self.modify(ip="192.0.2.99")))  # domain is used
    self.host.master = False
    self.assertFalse(connection_moved(self.host, self.modify(master=True)))      # to HTTPS

def test_the_ip_counts_when_there_is_no_domain(self):
    self.host.domain = ""
    self.assertTrue(connection_moved(self.host, self.modify(domain="", ip="192.0.2.99")))
```

- [ ] **Step 2: Run** `../../../.venv/Scripts/python -m unittest tests.test_hosts -v`. Expected: import error for `HostConnection`.
- [ ] **Step 3: Implement the backend.** `has_password` is a property on the `Host` model. `_get_xui_for_host` and both middleware endpoints use `HostConnection.from_orm(...)`. `modify_host` turns `PasswordRequired` into HTTP 400 with the detail `Enter the password again: the panel address, port, path or HTTPS changed`. `copy_host` still copies the password inside the server.
- [ ] **Step 4: Update `tests/test_x_ui_api.py`:** the client tests build a `HostConnection`; `SimpleNamespace`-style hosts in the job tests carry a `password`. Add one test that `_get_xui_for_host` passes the stored password to `XUI`.
- [ ] **Step 5: Write the failing panel test** in `hosts.test.js`: open Edit for `{id: 1, has_password: true, ...}`, change the name, save. The `PUT` body has `password: ''`, and the field shows the helper text `Leave empty to keep the saved password`. For a new host the password is required.
- [ ] **Step 6: Implement the form change.** Initial values set `password: ''` over the row. The form sends only the fields of `initialForm` plus `id`, not the whole row.
- [ ] **Step 7: Run** the full backend suite and `yarn test --watchAll=false hosts`. Expected: all pass.
- [ ] **Step 8: Commit** `Keep host passwords out of API responses`

### Task 2: Read an x-ui inbound with an allow list

**Files:**
- Create: `src/inbounds/remote.py`
- Test: `tests/test_remote_inbound.py`

**Interfaces:**
- Produces:

```python
class RemoteInbound(NamedTuple):
    key: int
    remark: str
    params: Dict[str, Any]   # exactly the shape below; phase 2 stores it

class UnreadableInbound(ValueError): ...

def read_inbound(obj: Dict[str, Any], option: Optional[Dict[str, Any]] = None) -> RemoteInbound
```

`option` is the matching row of x-ui's `/inbounds/options`; it supplies the node address and the WireGuard public key. Its private keys are ignored.

`params` always has `protocol`, `enable`, `internal_only`, `address` (or `None`), `port`, `network` (or `None`), `security` (default `"none"`). It has these groups only when they hold something:

| Group | Keys, with the x-ui source |
|---|---|
| `settings`: VLESS | `encryption`, only when set and not `none` |
| Shadowsocks | `method`; `password` only when the method starts with `2022` |
| Hysteria | `version` (default 2); `obfs`, `obfs_password`, `packet_size` from the first `salamander` UDP mask; `hop_ports` from the first `udphop` UDP mask (`remotePorts`), else `finalmask.quicParams.udpHop.ports` |
| TUIC | `congestion_control` (default `bbr`), `udp_relay_mode`, `sni`, `alpn`; from `option.tuicServer`, else `settings.server`, else `settings` |
| MASQUE | `path` from `masqueSettings` |
| WireGuard | `public_key` (`option.wgPublicKey`), `mtu`, `dns` |
| AmneziaWG | `publicKey`, `mtu`, `primaryDns`, `secondaryDns`, `clientAllowedIPs`, `jc`, `jmin`, `jmax`, `s1`-`s4`, `h1`-`h4`, `i1`-`i5`, `headerProtectionKey`, `contentPaddingAddition`, `rekeyAfterTime`, `rekeyTimeout`, `rejectAfterTime`, `keepaliveTimeout`, `maxHandshakeAttempts`, `randomTrailers`, `disableCookies`; from `option.awgServer`, else `settings.server` |
| MTProto | `domain` from `settings.fakeTlsDomain`, default `www.cloudflare.com` |
| HTTP, Mixed | `user`, `password` of the first complete account; for Mixed only when `auth` is `password` |
| Tunnel, TUN, unknown types | nothing; `params` holds only the always-present keys |
| `transport`: `tcp` | `header_type`; for `http` also `path` (first), `host` |
| `ws`, `httpupgrade` | `path`, `host` (own field, else the `Host` header) |
| `grpc` | `service_name`, `authority`, `multi_mode` |
| `kcp` | `header_type`, `seed`, `mtu`, `tti`, with the `mkcp-legacy` mask rules |
| `xhttp` | `path`, `host`, `mode`, `extra` as `buildXhttpExtra` makes it. `splithttp` is read as `xhttp` |
| `finalmask` | Known mask types only, without `filter`, `proxy-protocol` and `xmc.yggdrasil.allow` |
| `tls` | `sni`, `alpn`, `fingerprint`, `ech`, `pins`, `verify_name`, `cipher_suites` |
| `reality` | `sni` (first name), `public_key`, `short_id` (first), `fingerprint`, `spider_x`, `mldsa65_verify` |

The reference is 3x-ui **v3.13.0**, `internal/sub/service.go`: `applyShareNetworkParams`, `buildXhttpExtra`, `extractKcpShareFields`, `applyShareTLSParams`, `applyShareRealityParams`, `genHysteriaLink`, `normalizeFinalMask`, `dropServerOnlyFinalMasks`, `resolveInboundAddress`. Port the rules, not the code. Read each value from its exact place in the object; do not copy x-ui's deep key search, which could pick up a server value.

`address` follows `shareAddrStrategy`: `node` (default) is node, then listen; `listen` is listen, then node; `custom` is `shareAddr`, node, listen. A listen address counts only when routable. `internal_only` is true for a loopback or socket listen, or when `fallbackParent` is set.

- [ ] **Step 1: Write the failing tests.** One example per row of the table, built as x-ui returns it, each comparing the whole `params` dict with `assertEqual`, so an extra key fails. Plus:

```python
SECRETS = {"privateKey": "SECRET-1", "mldsa65Seed": "SECRET-2", "decryption": "SECRET-3",
           "secretKey": "SECRET-4", "private_key": "SECRET-5"}

def test_no_server_secret_survives_for_any_type(self):
    for obj, option in ALL_EXAMPLES:   # each has SECRETS, certificates and clients planted
        with self.subTest(obj["protocol"]):
            self.assertNotIn("SECRET", json.dumps(read_inbound(obj, option).params))

def test_settings_as_text_and_as_object_read_the_same(self): ...
    # json.dumps(settings) and json.dumps(streamSettings) give an equal RemoteInbound

def test_an_unknown_type_is_listed_with_no_details(self):
    got = read_inbound({"id": 9, "protocol": "brandnew", "port": 1, "enable": True, "settings": {"x": 1}})
    self.assertEqual(got.params["protocol"], "brandnew")
    self.assertNotIn("settings", got.params)

def test_a_reply_that_cannot_be_read_raises_one_known_error(self):
    for bad in ({}, {"id": 1}, {"id": 1, "protocol": "vless", "port": "x"},
                {"id": 1, "protocol": "vless", "port": 1, "streamSettings": "{"},
                {"id": 1, "protocol": "vless", "port": 1, "streamSettings": []}):
        with self.subTest(bad), self.assertRaises(UnreadableInbound):
            read_inbound(bad)

def test_the_error_does_not_quote_the_reply(self): ...
    # streamSettings "{SECRET-1" -> "SECRET" not in str(error)
```

`settings` or `streamSettings` that is missing, `null` or empty text counts as empty, not as an error.

- [ ] **Step 2: Run** `../../../.venv/Scripts/python -m unittest tests.test_remote_inbound -v`. Expected: module not found.
- [ ] **Step 3: Implement `read_inbound`** with one small reader function per group and a dictionary from protocol to reader.
- [ ] **Step 4: Run the same command.** Expected: all pass.
- [ ] **Step 5: Commit** `Read x-ui inbounds through an allow list`

### Task 3: The connection check

**Files:**
- Create: `src/hosts/check.py`
- Modify: `src/middleware/x_ui.py`, `src/middleware/router.py`
- Test: `tests/test_host_check.py` (new), `tests/test_x_ui_api.py`

**Interfaces:**
- Consumes: `HostConnection`, `connection_moved` (Task 1).
- Produces, in `x_ui.py`:
  - `XUIAuthenticationError(message, kind)` with `kind` one of `"path"`, `"plain_http"`, `"credentials"`, `"two_factor"`, `"token"`.
  - `XUI(host, api_token=None, timeout: Optional[float] = None)`, passed on to `MHSANAEI`; `None` means `config.X_UI_REQUEST_TIMEOUT`. All requests use it.
  - `MHSANAEI.get_status() -> Optional[Dict]` (`GET /server/status`, its `obj`) and `MHSANAEI.list_inbounds() -> Optional[List[Dict]]` (`GET /inbounds/list`; `None` on any failure, `[]` when there are none).
- Produces, in `check.py`:

```python
class CheckStep(BaseModel):
    key: str        # address, port, https, sign_in, version, xray, inbounds, customer_addresses
    status: str     # ok, warn, fail, skipped
    message: str

class CheckedInbound(BaseModel):
    key: int
    remark: str
    protocol: str
    port: int
    enable: bool

class HostCheck(BaseModel):
    ok: bool        # no step failed
    steps: List[CheckStep]
    inbounds: List[CheckedInbound] = []

class CustomerAddress(NamedTuple):
    name: str
    address: str
    port: int
    udp: bool

def check_host(conn: HostConnection, selected: Optional[Dict[int, str]] = None,
               addresses: Sequence[CustomerAddress] = ()) -> HostCheck
def customer_addresses(db_host: Host) -> List[CustomerAddress]
```

`selected` maps x-ui id to Elora name. The spec's "Path" and "Sign-in" rows are one step here, because one request answers both; the message tells them apart.

**Messages** (exact; `{}` is filled in):

| Step | Status | Message |
|---|---|---|
| address | fail | `{address} was not found. Check the panel address.` |
| port | fail, refused | `{address} refused port {port}. Check the port, and that x-ui is running.` |
| port | fail, timeout | `No answer on port {port}. A firewall may block it.` |
| port | ok | `Port {port} is open, {ms} ms` |
| https | skipped | `HTTPS is off. The password is sent without encryption.` |
| https | ok | `Certificate is valid for {days} more days` |
| https | warn, under 14 days | `Certificate expires in {days} days` |
| https | warn, not trusted (fail when `X_UI_VERIFY_SSL` is on) | `Certificate is not trusted: {reason}` |
| https | fail | `Port {port} does not speak HTTPS. Turn HTTPS off, or check the port.` |
| sign_in | `plain_http` | `Port {port} expects HTTPS. Turn HTTPS on.` |
| sign_in | `path` | `x-ui did not answer at this path. Check the panel path; it ends with /panel/api.` |
| sign_in | `credentials` | `x-ui refused the username or password. After several wrong tries it also blocks correct ones for a while.` |
| sign_in | `two_factor` | `This x-ui asks for a two-factor code. Use an API token instead.` |
| sign_in | `token` | `x-ui refused the API token.` |
| sign_in | any other error | `x-ui stopped answering during sign-in.` |
| version | fail, below 3.5.0 | `x-ui {version} is too old. Elora needs 3.5.0 or newer.` |
| version | warn, not readable | `x-ui did not report its version. Elora needs 3.5.0 or newer.` |
| xray | warn | `Xray is not running on this server.` |
| inbounds | ok | `{count} inbounds found` |
| inbounds | warn | `Not in x-ui: {names}.`, `Off in x-ui: {names}.`, `{count} could not be read.`, those that apply |
| inbounds | fail | `x-ui did not return its inbounds.` |
| customer_addresses | ok / warn | `{count} addresses answer` / `No answer: {name} ({address}:{port}), ...` |
| any | skipped after a failure | `Not checked` |
| any | skipped, out of time | `Not checked: the server is too slow` |

An ok or warn result of `customer_addresses` ends with ` Checked from the Elora server; customers may see something else.` and, when some were left out, ` {count} UDP addresses cannot be checked.`

**Rules**
- Limits: 30 s in total; 4 s per connection or request and 10 s for the inbound list, but never more than the time left. Sign-in makes up to five requests, so each gets at most a fifth of the time left. A step starts only when 2 s or more are left. Name lookup has no time limit of its own, so run it in a worker thread and do not wait for the thread at the end.
- `address`, `port`, `sign_in` and a too-old `version` stop the check, and so does `https` when it fails. `xray`, `inbounds` and `customer_addresses` do not.
- Sign-in kinds: HTTP 400 with `HTTP request to an HTTPS server` in the body is `plain_http`; 404 or an answer that is not x-ui JSON is `path`; `success: false` is `credentials`, or `two_factor` when `POST {panel}/getTwoFactorEnable` answers `obj: true`. After a successful login, `get_status()` returning `None` is `path`.
- `customer_addresses` takes the shown configs of the host's enabled inbounds, without test-only ones, each address and port once, the first 20. KCP is UDP. They are tried side by side.
- An unexpected exception inside a step gives that step `fail` with `The check failed. See the server log.` and logs only the exception's type name.

**Endpoints** (both need an admin; both answer `HostCheck`)
- `POST /middleware/hosts/{host_id}/test-connection`: the saved host, with its inbounds as `selected` and its customer addresses.
- `POST /middleware/hosts/test-connection`: body `HostCheckRequest(HostConnection)` with `password: Optional[str]`. With an `id` and a blank password it uses the saved password, unless `connection_moved(...)`: then HTTP 400 with the detail from Task 1. An unknown `id` is 404.

- [ ] **Step 1: Write the failing tests.** Use real local sockets for `port` and `https` (a listening socket on `127.0.0.1` with port 0; a closed one; one that accepts and stays silent), and patch `XUI` for the later steps.

```python
def test_each_failure_names_its_step_and_skips_the_rest(self):
    # one case per fail row above: (setup, failing key, exact message)
    ...
    self.assertEqual([s.key for s in result.steps], ALL_KEYS)   # always all 8, in order
    self.assertTrue(all(s.status == "skipped" for s in result.steps[failed + 1:]))

def test_a_healthy_host_is_ok(self): ...            # ok is True, 2 inbounds listed
def test_https_off_on_an_https_port_says_so(self): ...
def test_a_self_signed_certificate_only_warns(self): ...   # and fails with _VERIFY_SSL on
def test_a_silent_server_ends_in_time(self): ...    # limits patched to 0.2 s; under 2 s in total
def test_a_selected_inbound_that_is_missing_or_off_is_named(self): ...
def test_nothing_secret_is_in_the_result(self): ...  # password, and a planted raw reply text
def test_a_moved_host_needs_the_password_and_nothing_is_contacted(self): ...  # 400, XUI not called
def test_an_unreadable_inbound_is_counted_and_the_others_are_listed(self): ...
```

Do not commit a private key: the self-signed case patches the TLS handshake helper to raise `ssl.SSLCertVerificationError`.

- [ ] **Step 2: Run** `../../../.venv/Scripts/python -m unittest tests.test_host_check -v`. Expected: module not found.
- [ ] **Step 3: Implement `x_ui.py` changes,** then `check.py`, then the endpoints. Remove the old `result`/`error_type` answer and update its test in `tests/test_x_ui_api.py`.
- [ ] **Step 4: Run the full backend suite.** Expected: all pass.
- [ ] **Step 5: Commit** `Check a host step by step`

### Task 4: Zone filter on the hosts list

**Files:**
- Modify: `src/hosts/router.py`, `src/hosts/service.py`
- Test: `tests/test_hosts.py`

**Interfaces:** `get_hosts(..., host_zone_id: int = 0)`; the route's query parameter is `zone_id: int = 0`, which the panel already sends. `0` means all. `host_search(q: str)` returns the search condition that `get_hosts` uses today inline.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_zone_filter_filters(self):
    hosts, total = get_hosts(self.db, host_zone_id=self.other_zone.id)
    self.assertEqual(([h.name for h in hosts], total), (["Other"], 1))
    self.assertEqual(get_hosts(self.db)[1], 2)

def test_search_by_port_works_on_postgresql(self):
    # PostgreSQL has no ILIKE for an integer column; SQLite accepts it
    self.assertEqual(get_hosts(self.db, q="2053")[1], 1)
    sql = str(host_search("2053").compile(dialect=postgresql.dialect()))
    self.assertIn("CAST(host.port AS VARCHAR)", sql)
```

- [ ] **Step 2: Run them.** Expected: `unexpected keyword argument 'host_zone_id'`.
- [ ] **Step 3: Implement.** Cast `Host.port` to `String` in the search.
- [ ] **Step 4: Run** `tests.test_hosts`. Expected: pass.
- [ ] **Step 5: Commit** `Make the zone filter on Hosts work`

### Task 5: Check dialog in the panel

**Files:**
- Create: `panel/src/pages/hosts/check/index.js`
- Modify: `panel/src/pages/hosts/index.js`, `panel/src/pages/hosts/add_edit/AddEdit.js`
- Test: `panel/src/pages/hosts/hosts.test.js`

**Interfaces:**
- Consumes: both endpoints and `HostCheck` from Task 3.
- Produces: `<HostCheckDialog ref />` with `ref.current.run(url, body, hostName)`. Phase 4 reuses it.

**Behaviour**
- Opens at once with `Checking {hostName}...` and a progress indicator, then lists the 8 steps: an icon, a title and the message. Status is also given as text (`OK`, `Warning`, `Failed`, `Skipped`), not by colour alone. The result is announced (`role="status"`).
- Titles: Address, Port, HTTPS certificate, Sign-in, x-ui version, Xray, Inbounds, Customer addresses.
- **Test again** repeats the same request. A request error shows the server's `detail`, else `The check could not run. Try again.` Closing while it runs ignores the late answer.
- The list's **Test** action uses the saved-host endpoint. The form gets a **Test connection** button that sends the unsaved values and does not save or close the form.
- The old result dialog, its state and `console.log` go.

- [ ] **Step 1: Write the failing tests**

```js
test('Test on a saved host lists every step', ...)
  // post called with 'middleware/hosts/1/test-connection'; 'Failed' and the message are on screen
test('Test connection in the form sends the unsaved values and saves nothing', ...)
  // post called once, with 'middleware/hosts/test-connection' and the typed port; put not called
test('a refused request shows the reason from the server', ...)
  // 400 with detail 'Enter the password again: ...' is shown in the dialog
test('Test again repeats the request', ...)
```

- [ ] **Step 2: Run** `yarn test --watchAll=false hosts`. Expected: the new tests fail.
- [ ] **Step 3: Implement** with the existing `modal_v2` and `button` components.
- [ ] **Step 4: Run** the panel tests, then `CI=true yarn build`. Expected: pass, no lint warnings.
- [ ] **Step 5: Commit** `Show the host check step by step`

### Task 6: Fingerprint of the subscription output

**Files:**
- Create: `scripts/subscription_fingerprint.py`
- Test: `tests/test_subscription_fingerprint.py`

**Interfaces:** `fingerprint(db, queries: Sequence[str] = ()) -> List[str]`, one line per zone and option: `zone=<id> option=<name> lines=<n> sha256=<64 hex>`. Command: `python scripts/subscription_fingerprint.py [--q TEXT ...]`.

- It calls `src.subscription.router.sub(...)` with `request=None, plain=True, info=False`, so phase 2 can change what is behind it. Options: `plain`, `develop`, `address` (`192.0.2.1`), and one `q=<n>` per `--q`, numbered so that the text is not printed. `resolve` is left out: it depends on DNS.
- Any account of the zone will do (lowest id). Its UUID is replaced by a fixed text before hashing. A zone without accounts prints `zone=<id> no account`.
- It never prints a link, name or address, and never writes to the database.

- [ ] **Step 1: Write the failing tests:** the same data gives the same lines; changing one config's path changes that zone only; two different accounts give the same hash; a test-only config changes only `develop`; the output contains neither the UUID nor an address.
- [ ] **Step 2: Run** `../../../.venv/Scripts/python -m unittest tests.test_subscription_fingerprint -v`. Expected: import error.
- [ ] **Step 3: Implement, then run again.** Expected: pass.
- [ ] **Step 4: Commit** `Add a fingerprint of the subscription output`

### Task 7: Verify and document

- [ ] **Step 1:** Full backend suite, all panel tests and `CI=true yarn build`. Expected: all pass.
- [ ] **Step 2:** `../../../.venv/Scripts/python -m black --check` on the changed Python files.
- [ ] **Step 3:** Browser check on a local backend with test data, at desktop width and 375 px: edit a host without a password, move it without one (refused), run a check against a closed port. The network tab shows no password in the hosts, inbounds and inbound config answers.
- [ ] **Step 4:** Security review of the branch with `backend-design:security-reviewer`. Fix what it finds and note it at the end of this plan.
- [ ] **Step 5:** Set phase 1 in `docs/ROADMAP.md` to `In review` with a link to this plan. Commit `Phase 1 of merged inbounds: verified`.

**Not in this phase:** API token control, optional IP and HTTPS label (phase 4); storing `params` and the last contact time (phase 2). A live check against a real x-ui needs the owner's server.

## Notes for later phases

**Phase 2, before inbounds are stored**
- Port x-ui's normalisation: `internal/util/streamcompat/refused_values.go` and `internal/util/maskcompat/` (salamander, udphop, xdns). Without it some obfuscated links are wrong.
- Check on x-ui 3.5.0 which fields `/inbounds/options` really gives (`wgPublicKey`, `awgServer`, `tuicServer`, `nodeAddress`). No public key means no link.
- Mixed: x-ui gives an open link only for `auth: noauth`. A missing or unknown `auth` counts as "cannot be shared", like a sign-in without a user.
- xmc Yggdrasil accounts and realm settings may hold a login. Parts that are passed on whole rely on a deny list in `remote.py`; prefer picking fields by name. An inline `key` outside `certificates` still passes: masks and custom xhttp headers may use that name.
- The link writer must also do what x-ui does on the fly: derive the REALITY spider path, the Hysteria pin as hex, the effective MTU, old fragment ranges, and the "unsafe" fingerprint for cipher suites. An empty AmneziaWG DNS is a real choice, not a missing value.
- `get_inbound_configs` orders by remark only. Order by `remark, id`, or check for duplicate remarks, before relying on `scripts/subscription_fingerprint.py`. Compare only runs with the same `--q` values in the same order, without edits in between and without any `error=` line.
- Try the script's read-only connection on PostgreSQL.

**Phase 4, with the new host form**
- A check holds a database connection while it runs (up to 30 s). Close it first.
- Limit the number and name length of the inbounds a check returns, and say "first 20 of N" for customer addresses.
- A missing leading "/" in the panel path asks for the password once too often.
- A copied host gets an invented IP that may belong to someone. Leave it empty until the owner fills it in. Do not let a host without a password be turned on.

**Own tasks**
- Redirecting hosts: the check reports them; the jobs still follow redirects, which can pass the sign-in on. Restrict this once no host depends on it (owner's decision).
- Replace the log lines in `x_ui.py` and `account_jobs.py` that hold x-ui's raw reply or a full exception text. `hide_parameters` does not cover the database driver's own text ("Failing row contains").
- "Delete all clients" in the panel closes as if it worked when the API answers `result: "ERROR"`.
- Small limits of the check: each redirect hop gets its own deadline, a sign-in that ends after the check gave up is not closed, a SOCKS proxy from the environment is ignored, and the search test for hosts compiles its condition on its own.
- A check test with a certificate made at run time; `REQUESTS_CA_BUNDLE` with `X_UI_VERIFY_SSL` on; an endless chunk-size line, bounded today by the deadline only.

## Security review (2026-12-24)

Read-only review of the whole branch: nothing critical or high.

| Finding | Result |
|---|---|
| A database error could write a host password to the log | Fixed: the engine hides parameters |
| A copied host kept the password under an invented address | Fixed: a copy has no password |
| A compressed reply could grow without limit during a check | Fixed: the check refuses compressed replies |
| Server-only values could pass the inbound reader | Fixed, except an inline `key` (see phase 2) |
| An API token or a customer's key could reach a log line | Fixed |
| Redirects are followed, the sign-in with them | The check reports them; the jobs' client is unchanged (see own tasks) |
| A check holds a database connection; its answer has no size cap | Phase 4 |

## Before the release

- CI on Linux must pass: the cut-off of a silent connection was tried on Windows only.
- Try the check on a real x-ui server, and on PostgreSQL.
- Install `requirements.txt`: with `requests` older than 2.32 the cut-off does nothing.
- The operator help (pull request 146) describes the old Hosts page: the fields, Test, Copy and the zone filter. Update `reference/hosts.md` in English and Persian once both are merged, or here if 146 is merged first.
- Owner: copies of hosts made before this release still hold the real password under an invented address. Correct or delete them.
- Owner: search the backend logs for `[parameters:`. Change any host password found there.

## Checked (2026-12-25)

- After merging main (2026-12-25), with its packages: 1,396 backend tests, 220 panel tests, the `CI=true` build, `black --check` and the help check pass.
- `bounded.py` depends on the function through which `requests` gets a connection; 2.32 changed it, and the check tests then hang. Run `tests.test_host_check` after each `requests` update.
- In a browser at 1024 and 375 px with made-up hosts: a closed port and an unknown address are named; moving a host without its password is refused; a rename keeps the password; a copy has none and is off; no password in the answers for hosts, inbounds and configs.
- With those packages, over real HTTPS with a self-signed certificate: password and token sign-in work; a server that goes silent or never stops sending is cut off within 8 s. The real host, inbound and config routes return no password.
- Added while checking: error messages stay 5 seconds, and one panel test may take 20 seconds (the order form test takes 4.4 s alone).
