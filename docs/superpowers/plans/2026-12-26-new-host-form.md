# New host form (phase 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** One host form that connects, lists the inbounds in x-ui, and saves the ticked ones in one step; turning off and removing really stops the accounts on the server.

**Architecture:** `src/inbounds/accounts.py` holds the only code that turns off, counts and deletes accounts of an inbound; jobs and routes call it under one lock per host. `src/hosts/save.py` holds the one-step save. The panel gets one form for new, edit and copy.

**Tech Stack:** FastAPI 0.125, Pydantic v1, SQLAlchemy 2, Alembic; React 18, MUI 5, Formik.

**Spec:** `docs/superpowers/specs/2026-12-24-merged-inbounds-design.md` ("Host form", "Turning off and removing", "Changing the flow", "Address of a link", "Data and upgrade").

## Global Constraints

- Python 3.13, no `match`, no `X | Y` unions; Pydantic v1; never edit a committed Alembic revision; one Alembic head (now `b6d1e8c3a7f2`).
- `fastapi_responses` never ends when two module functions call each other. No mutual recursion.
- Clients in x-ui that Elora did not make are never touched. Elora's are those where `get_account_real_email(email)` is not None.
- A background change (refresh, turning off, flow) never changes `modified_at`, and only writes to the row it loaded (same id, key, host).
- Nothing holds a database transaction while x-ui is asked.
- No answer, log line or activity entry holds a password, token, address, path, key or x-ui's reply.
- Every changing route and job is listed in `tests/test_activity_complete.py`, every action in `src/activity/actions.py`, new editable columns in `src/activity/changes.py`.
- The previous version must still read new rows: old required columns stay filled.
- `modify` calls that leave out `inbounds` change no inbound. Removal is always an explicit list.
- Smallest complete change; tests first.

## Review Focus

- A job run that began before a turn-off or removal: it must not enable or add accounts after it.
- x-ui answers "success" but skipped a client: the inbound stays "Turning off".
- Host unreachable in the middle of removing several inbounds: nothing is removed in Elora, and the accounts already deleted come back with the next sync.
- An off host is turned on while turning off is unfinished: its accounts end up on.
- Two inbounds with the same port but another id after a copy: only id, type and port together match.

---

### Task 1: Columns and the address for customer links

**Files:** create one revision in `src/migration/alembic/versions/` (down_revision `b6d1e8c3a7f2`); modify `src/hosts/{models,schemas,service}.py`, `src/inbounds/{models,links}.py`, `src/activity/changes.py`; tests `tests/test_hosts.py`, `tests/test_inbound_links.py`, a migration test like `tests/test_inbound_link_migration.py`.

**Produces:**
- `Host.link_address: String(128)` null; `Inbound.accounts_off: String(16)` null, values `ACCOUNTS_OFF_PENDING = "pending"`, `ACCOUNTS_OFF_DONE = "done"` (constants in `src/inbounds/schemas.py`); `Inbound.flow_pending: Boolean` null.
- Migration also sets `domain = ip` for hosts whose domain is null or `''`, except where another host already has that domain. Downgrade drops the columns only.
- `links.host_address(host)` = `link_address or domain or ip or ""`; `Inbound.link_defaults` and `link_search` use the same order. `HostConnection.address` does not change.
- Schemas: `Host.link_address: Optional[str]`, `Host.ip: Optional[str] = None`. On write a blank `ip` is stored as the domain (`filled_ip`); when the domain changes and the old `ip` was the old domain, it follows. `HostResponse.ip` is `None` when it equals `domain`.
- Validators on `HostCreate`/`HostModify`: `domain` and `link_address` are stripped and must be a host name or an IP address with no scheme, port, path or space; a bare IPv6 address gets brackets; `api_path` becomes `/a/b` (one leading slash, no trailing one; empty stays empty); `port` 1-65535; texts limited to their column's length (`username` 34, the rest 128, `api_path` 400). `connection_moved` ignores a missing leading slash.
- `FIELDS["host"]`: `link_address` in the named-only part.

**Tests:** address order for a following link (own, advertised, `link_address`, domain); a pinned link does not change; `?q=` finds a blank link by `link_address` and no longer by the panel address then; blank ip create/edit/response; migration fills an empty domain and leaves a taken one; each refused address form; IPv6 brackets.

### Task 2: Turning off accounts, one lock, and the jobs

**Files:** create `src/inbounds/accounts.py`, `tests/test_inbound_accounts.py`; modify `src/jobs/account_jobs.py` (small edits only: another branch changes the traffic job), `src/inbounds/refresh.py`, `src/activity/actions.py`, `tests/test_activity_complete.py`, `tests/test_phase1_jobs_capacity.py` where needed.

**Produces (in `accounts.py`):**
- `host_lock(host_id: int) -> threading.Lock`: always the same lock for a host. One process runs Elora, so a lock in memory is enough (say so in a comment).
- `count_traffic(db, xui, inbound, stats) -> bool`: the body now in `sync_accounts_traffic`, moved, so both use the same rules (skips unknown and disabled accounts, `GLOBAL_TRAFFIC_RATIO`, reset before saving). The turn-off resets with one `bulk_reset_traffic` instead of one request per customer; the job keeps today's per-client reset.
- `accounts_are_off(db, xui, inbound) -> bool`: at most 4 reads. Read; if Elora's clients are enabled, `bulk_disable_clients`; else if countable traffic is left, count it; else return True. Nothing but a clean read returns True.
- `delete_accounts(db, xui, inbound) -> bool`: `accounts_are_off`, then `bulk_delete_clients(keep_traffic=False)`, then a read without Elora's clients.
- An inbound that `get_inbound` does not return counts as gone only when `list_inbounds()` answers without its id. An inbound with another protocol than saved is not touched and counts as finished. No answer: raises `NotReached(RuntimeError)`.
- `turn_off_waiting(host_id: Optional[int] = None) -> None`: own session; for each host with inbounds that have `accounts_off == "pending"` and are off (own switch or the host's), sign in with `XUI(host, timeout=STEP_SECONDS)`, take the host's lock for each inbound, run `accounts_are_off`, set `"done"` only where the row is still pending and still off. A host that failed waits 1, 2, 4 ... at most 60 minutes, kept in memory; a call with `host_id` ignores the wait. Records `inbound.accounts_off` (counts and ids only) when done.
- `still_on(db, inbound) -> bool`: a fresh query that the row exists and it and its host are on.

**Jobs:** `clean_up_inbounds`, `sync_new_accounts` and `sync_accounts_traffic` do the work of one inbound inside `host_lock(inbound.host_id)` and skip it unless `still_on`. New job `turn_off_accounts` (`@as_job("turning accounts off")`, every `REVIEW_ACCOUNTS_INTERVAL` seconds, `max_instances=1`) calls `turn_off_waiting()`.

**Tests:** fake x-ui with real client lists. Disable, count, reset, done; x-ui skips one client, stays pending; reset enables clients again (older x-ui), ends disabled; traffic of a disabled account does not block "done"; other clients untouched; no reply; missing inbound; other protocol; another session turns the inbound off between the job's load and its step, nothing is added, enabled or counted (all three jobs); turned on again while the work runs, stays on; the growing wait; two calls count traffic once.

### Task 3: Turn off, remove and stop trying in the API

**Files:** modify `src/hosts/{service,router,schemas}.py`, `src/inbounds/{service,router,schemas}.py`, `src/middleware/router.py`, `src/activity/actions.py`; tests `tests/test_hosts.py`, `tests/test_inbounds_api.py`, `tests/test_activity_complete.py`.

**Produces:**
- `accounts.switched(db_inbound, was_on: bool)`: called by every edit after its values are set. On to off: `"pending"`; now on: `None`; else unchanged. "On" means own switch and host's switch. Turning a host off or on does this for each of its inbounds and never changes `inbound.enable`. After the commit a background task runs `turn_off_waiting(host_id)`.
- `DELETE /inbounds/{id}` and `DELETE /hosts/{id}` with `elora_only: bool = False`: under the host's lock, `delete_accounts` for each inbound (also when off), then the rows in one commit. x-ui not reached or not finished: 409 with `detail = {"code": "accounts_not_removed", "message": "..."}` and nothing removed. `elora_only=true` skips the server. The lock is waited for at most 30 seconds, then 409 `{"code": "busy", ...}`.
- `POST /middleware/hosts/{id}/turn-off-accounts` and `POST /middleware/inbounds/{id}/turn-off-accounts`: only for what is off now (else 409); sets `"pending"` where it is null, background run. `POST /middleware/hosts/{id}/stop-turning-off`: pending becomes null. Actions `host.accounts_off_asked`, `inbound.accounts_off_asked`, `host.accounts_off_stopped`.
- `InboundResponse.accounts_off`, `HostResponse.inbounds_on: int`, `HostResponse.accounts_off: Optional[str]` (`"pending"` if any inbound is pending, else `"unknown"` if any off inbound has null and the host is off, else null). The list of hosts loads this without one query per host.
- `PUT /inbounds/{id}`: `host_id` cannot change (409). `key` can change only while the inbound is missing, of another type, or not read yet (409 with a text otherwise). `POST /inbounds/` and `InboundCreate` as a route go away: Task 4 adds inbounds.
- `DELETE /host-zones/{id}` answers 409 "This zone still has hosts" while it has any.
- A host with no saved password cannot be turned on (400).
- `delete-all-clients` answers 409 for a paused inbound, and works under the host's lock.

**Tests:** host off then on with one inbound off before: that one stays off and only the others come back; delete reached, unreachable, `elora_only`; removing clients of others never happens; an off host is cleaned before deletion; stop and ask again; zone refusal; key change rules.

### Task 4: Save the host and its inbounds in one step

**Files:** create `src/hosts/save.py`, `tests/test_host_save.py`; modify `src/hosts/{check,schemas,router,service}.py`, `src/inbounds/{refresh,service,switch}.py`, `src/middleware/router.py`, `src/activity/actions.py`.

**Produces:**
- `CheckedInbound` adds `network`, `security`, `flow: Optional[str]` (what a new inbound would get), `can_flow: bool`, `internal_only: bool`, `available: bool`. `src/inbounds/remote.py`: `is_available(params) -> bool` = protocol in `writer.TYPES` and not a Shadowsocks method that starts with `2022-`; `default_flow(params) -> Optional[str]` = `xtls-rprx-vision` for VLESS on TCP with TLS or REALITY and flow not disabled. `can_flow` uses the rule of `writer._has_flow` (make it public as `has_flow`).
- The check returns at most 500 inbounds, names cut at 128 characters.
- Both check routes end their transaction before they ask x-ui.
- Request: `HostCreate.inbounds: List[PickedInbound] = []`, `HostModify.inbounds: Optional[List[PickedInbound]] = None`, `HostModify.removed_inbounds: List[int] = []`, `HostModify.elora_only: bool = False`. `PickedInbound(SafeTexts)`: `key: int`, `remark: str` (1-128, not blank), `flow: Optional[InboundFlow]`, `copy_of: Optional[int]`. A key twice: 422.
- `save.save_host(db, db_host: Optional[Host], values, zone) -> Host`:
  1. Checks that need no server: password rule, zone exists, no other host has the address or IP, `removed_inbounds` belong to this host.
  2. New keys (not on this host): sign in with the *new* values and read the list, plus the options when an inbound is on a node. Each new key must be there, readable and `is_available`; otherwise 409 `{"code": "inbound_not_available", ...}` with its name. Not reached: 409 `{"code": "not_reached", "message": <contact_error>}`.
  3. `removed_inbounds`: `delete_accounts` with the *saved* connection, under the host's lock until the commit; failure as in Task 3.
  4. One commit: host, removed rows, changed name and flow of saved inbounds, new rows with `settings` from step 2 and one blank link (`enable=False` when `internal_only`). New rows on an off host get `accounts_off="done"`.
- `copy_of`: only on new rows. Copies the source's links as following links: `switch.switched(link)` gives the values that differ from x-ui, then `address` becomes blank when it is the old host's address, its `link_address` or its IP. A pinned source link, or one that keeps an own address, is created with `enable=False`. Nothing to copy from: one blank link. Recorded as `host.copied` with `copy_of`; the old copy route and `copy_host` go away.
- `create_host`/`create_inbound` no longer commit by themselves.

**Tests:** create with several at once, all or nothing (last key missing: no host row); edit without `inbounds` changes none; unreachable host: rename and turn off work, a new tick gives `not_reached`; x-ui is read with the new address and removal with the old; settings come from x-ui, not from the request; coming-later type refused; `internal_only` link hidden; node address; copy with overrides, pinned link, other port; name and flow edit; two-key duplicate; activity entries hold no address.

### Task 5: Changing the flow

**Files:** modify `src/jobs/account_jobs.py`, `src/middleware/x_ui.py`, `src/inbounds/{accounts,service}.py`, `src/hosts/save.py`; tests `tests/test_inbound_accounts.py`, `tests/test_x_ui_api.py`.

**Produces:**
- Editing `flow` to another value sets `flow_pending = True` (both edit paths). New rows and the upgrade never do.
- `XUI.api.bulk_set_flow(emails, flow: Optional[str]) -> bool`: `POST /clients/bulkAdjust` with `{"emails": [...], "flow": <flow> or "none"}` (x-ui 3.5.0 and newer have it).
- In `clean_up_inbounds`, after the other changes: `accounts.apply_flow(db, xui, inbound, clients)`. Wrong clients (Elora's, whose account stays) get `bulk_set_flow`; the flag is cleared only by a run whose read shows no wrong client, and only where the row still has the flow that was compared. When x-ui does not allow a flow there (`has_flow` is false), the flag is cleared without comparing.

**Tests:** set, clear, already right, not supported, x-ui refuses (flag stays), edited again meanwhile (flag stays), no comparison without the flag.

### Task 6: The host form

**Files:** `panel/src/pages/hosts/add_edit/{index,AddEdit}.js`, new `panel/src/pages/hosts/add_edit/Picker.js`, new `panel/src/pages/hosts/check/Steps.js` (the list of steps, shared with the dialog), `panel/src/pages/hosts/{index,hosts.test}.js`; tests in `hosts.test.js` and `add_edit/form.test.js`.

- One form for new, edit and copy, on one page of a dialog that is full screen on a phone. Order and texts as in the spec's sketch: 1 Connection, 2 Inbounds, 3 Options. No type field, no "Master": "Use HTTPS".
- Sign in with: radio "Username and password" / "API token"; the token hides Username and sends `username: "api_token"`.
- **Connect** shows the steps in the form and fills the picker. Changing address, port, path, HTTPS or sign-in afterwards asks to connect again before new inbounds can be ticked.
- Edit shows the saved inbounds ticked at once, without connecting. Rows: tick, type, network, security, port, Name, Flow (only when `can_flow` or a flow is saved). Unavailable types: "Coming later", cannot be ticked. A saved one that x-ui no longer has: "Missing in x-ui", still ticked. "Select all" with "3 of 5 selected" covers what can be ticked.
- Names start with x-ui's name (or `<type> <port>` when blank), flow with `flow`.
- Text under the picker: "1,240 active accounts in zone Germany will be created on 3 inbounds within about a minute." The number comes from `GET /host-zones/{id}/active-accounts` (`{"total": n}`, owner only; add it in `src/hosts/router.py` with a test). Zone change on edit warns as in the spec.
- Unticking saved inbounds asks before saving: names, how many links are deleted, accounts are deleted on the server. A `accounts_not_removed` answer offers "Remove from Elora only" with the text that accounts stay on the server.
- Turning the host off asks before saving: how many inbounds and active accounts. A flow change on a saved inbound shows that connections may drop for a few minutes.
- Copy opens the form: settings filled, name "<name> copy", address, IP, password and "Address for customer links" empty, host off. After Connect, inbounds with the same id, type and port are ticked with their name and flow, and `copy_of`.
- `inbounds` is sent only when the picker was changed or it is a new host.

### Task 7: States and actions on the two pages

**Files:** `panel/src/pages/hosts/{index,columns}.js`, `panel/src/pages/inbounds/{index,columns,state}.js`, `panel/src/pages/inbounds/add_edit/{index,AddEdit}.js`, `panel/src/pages/inbounds/testing/data.js`, their tests.

- Inbound accounts state: "On", "Off", "Off: host is off", "Turning off", "Off, accounts may still work on the server" (with the action "Turn off on the server"). Hosts show the same for the host, with "Turn off on the server" and "Stop trying"; Stop trying says that accounts may still work there.
- Inbound form: Name, Flow, Accounts on; x-ui id only while it can change. Turning off asks first.
- Delete (host and inbound) says that accounts are deleted on the server; `accounts_not_removed` opens the second choice "Remove from Elora only".
- "New inbound" becomes "Add inbounds", which opens the Hosts page.
- `state.js`: the "Other type" text keeps its advice about the id, which stays editable there.

### Task 8: Help

**Files:** both languages of `operators/how-to/add-a-server`, `operators/reference/{hosts,inbounds,zones,automatic-jobs,activity-log}`, `operators/concepts/servers-and-configs`, `operators/getting-started/{first-setup,tour-of-the-panel}` where they mention the old form; `docs/help/manifest` if a source file is new.

`python scripts/check_help.py --base origin/claude/correct-links` and `--base origin/main` must both pass.
