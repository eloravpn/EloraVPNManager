# One inbound entity: implementation plan (phase 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Inbound and Inbound Config become one entity and one page, x-ui's settings are read into it every minute, and `/sub` answers stay byte-for-byte the same.

**Architecture:** A new table `inbound_link` is filled from `inbound_config`; every row is `pinned`, and today's function writes it. `/sub`, the host check and the panel read links only. A new module applies x-ui's reply to the saved inbound; the jobs feed it the reply they already download, and Refresh, the host check and saving a host feed it one inbound list. The old table and columns stay untouched for going back a version.

**Tech Stack:** Python 3.9, FastAPI 0.125, Pydantic v1, SQLAlchemy 2.0, Alembic, PostgreSQL 17; React 18, MUI 5, Formik, Yup.

**Spec:** [Merged inbounds and host setup](../specs/2026-12-24-merged-inbounds-design.md), phase 2.

## Global Constraints

- Python 3.9: no `match`, no `X | Y` at runtime. Pydantic v1 (`.dict()`, `class Config`, `orm_mode`).
- Never edit `.env` files or committed Alembic revisions. Never read `.env`; connect to no real database or server.
- Tests use in-memory SQLite with only the needed tables; never `Base.metadata.create_all()` without `tables=`.
- `/sub` output is byte-for-byte the same for every option (`plain`, `resolve`, `develop`, `address`, `q`, `info`, `size`), every zone and every stored row, also with NULL and empty values.
- `generate_vless_config` in `src/utils/xray.py` is not changed.
- Nothing writes to `inbound_config` any more, except the delete that follows its inbound or host.
- New rows still fill the old required columns of `inbound`; editing leaves the old columns of existing rows as they are.
- Refreshing never changes `modified_at` and writes only when something changed (last contact: once per host per run).
- Saved settings hold only what `read_inbound` returns. The API returns a summary, never the saved JSON. `last_error` holds only fixed texts of ours. No password, token, key or x-ui reply in a response, message or log.
- Every new route has `admin: Admin = Depends(Admin.get_current)`.
- New code lives under `src/inbounds/` and `panel/src/pages/inbounds/`: a new folder fails the help check.
- The repository is public: only made-up hosts (`example.com`) and addresses (`192.0.2.x`).
- Use the building blocks that exist. No new dependency.

## Calls made here

- **Order of equal names:** `/sub` sorted by name only, so equal names had no fixed order in PostgreSQL. It becomes name, then id.
- **Traffic is still counted on a paused inbound:** the accounts are found by email, and uncounted traffic is a stated failure.
- **Left for phase 3:** x-ui's `/inbounds/options` (node address, WireGuard key) and x-ui's own normalising of old values. No link reads saved settings yet, and the first refresh after phase 3 rewrites them.
- **Left for phase 4:** filling a host's empty domain from its IP, "address for customer links", copying a host's links, unfinished turn-off.

## Review Focus

1. An old config with NULL `enable`, `develop`, `host` or `sni`, or an enum stored as `default`: same link, or same absence, as before. (Task 1)
2. x-ui reuses an inbound id for another protocol between two runs: no account is added, changed or deleted there. (Task 3)
3. x-ui answers, but one inbound's reply is broken or the save fails: accounts on the other inbounds still sync. (Task 3)
4. An admin changes an inbound's x-ui id or host: the new target is not judged by the old copy. (Tasks 2, 3)
5. Going back a version: an inbound created or deleted by either version does not break the other. (Tasks 1, 2)

---

### Task 1: Links table, and `/sub` reads it

**Files:**
- Create: `src/migration/alembic/versions/a4c8e1f7b2d5_add_inbound_links.py`, `src/inbounds/links.py`, `tests/test_inbound_links.py`, `tests/test_inbound_link_migration.py`
- Modify: `src/inbounds/models.py`, `src/hosts/models.py`, `src/subscription/router.py`, `src/hosts/check.py`, `scripts/seed_subscription_test_accounts.py`, `.github/workflows/ci.yml`, `tests/test_subscription_fingerprint.py`, `tests/test_host_check.py`, `tests/test_subscription.py`

**Interfaces — produces:**
- Model `InboundLink` in `src/inbounds/models.py`, table `inbound_link`: `id`; `inbound_id` (FK `inbound.id`, `ondelete="CASCADE"`, not null, indexed); `remark`(128), `port`, `domain`, `host`, `sni`, `address` (128 each), `path`, `pbk`, `sid`, `spx`, `alpn` (400 each), `enable` (default True), `develop` (default False), `finger_print`, `security`, `network`, `type` (String(32), nullable), `pinned` (Boolean, not null, default True), `created_at`, `modified_at` as elsewhere; the `alpns` property as on `InboundConfig`. `Inbound.links` with cascade `all, delete-orphan`, ordered by remark, id; `InboundLink.inbound`.
- `InboundConfig` moves unchanged into `src/inbounds/models.py` (without `alpns` if nothing uses it there), with its relationship and cascade: PostgreSQL refuses to delete an inbound whose old rows remain. `src/inbound_configs/` keeps importing it until Task 2.
- `Inbound`: `settings` (`JSON(none_as_null=True)`, nullable), `missing_since` (DateTime, nullable), `other_protocol` (String(64), nullable).
- `Host`: `last_contact_at` (DateTime, nullable), `last_error` (String(255), nullable).
- `src/inbounds/links.py`:
  - `write_link(link: InboundLink, uuid: str, address: Optional[str], remark: str) -> str` — today's call of `generate_vless_config`, moved out of the router.
  - `is_shown(link: InboundLink, develop: bool = False) -> bool` — link, inbound and host on, and `develop is not True` unless asked. Same truth rules as today.
  - `get_links_of_zone(db: Session, host_zone_id: int, q: Optional[str] = None) -> List[InboundLink]` — same joins and same five `ilike` fields as `get_inbound_configs`; no zone filter when `host_zone_id` is not above 0, as today; order `remark, id`; loads inbound and host in the same query.

- [x] **Step 1: Migration test.** `tests/test_inbound_link_migration.py`: build the *old* `host_zone`, `host`, `inbound` and `inbound_config` with their own `sa.Table` definitions (native `sa.Enum` with the member names, so PostgreSQL uses real enum types), insert rows, run only this revision's `upgrade()` as `tests/test_referral_unseed_migration.py` does, then assert:
  - every enum name becomes its value: security `default`→`tls`, `none`, `tls`, `reality`; fingerprint `default`→`none`, `none`, `chrome`, `firefox`; type `default`→`vless`, `VMess`→`vmess`, `VLESS`→`vless`, `Trojan`→`trojan`, `Shadowsocks`→`shadowsocks`; all seven networks unchanged;
  - every other column is equal, NULL stays NULL and `''` stays `''`, `alpn` is the same text, both timestamps are kept, `pinned` is true;
  - new ids rise in the order of the old ids; a row without an inbound is not copied, and the log says how many were left out;
  - `inbound_config` is unchanged; deleting an inbound (after its old config rows) with plain SQL deletes its links (SQLite needs `PRAGMA foreign_keys=ON`).
  Engine: `os.environ.get("MIGRATION_TEST_URL", "sqlite://")`.
- [x] **Step 2: Writer test.** `tests/test_inbound_links.py` keeps a frozen copy of today's `_build_inbound_links` and calls `generate_vless_config`. For rows covering all networks, securities and fingerprints, flow set and not set, ALPN, Persian names, NULL and empty `host`/`sni`/`pbk`/`sid`/`spx`, NULL `enable`, NULL `develop`, and link, inbound and host off, assert `sub()` equals the frozen output for `plain`, base64, `develop`, `address`, `resolve` (patch `socket.gethostbyname`), `q` on each of the five fields, and `info` true and false. Two links with equal names come in id order.
- [x] **Step 3: Run both** — `python -m unittest tests.test_inbound_links tests.test_inbound_link_migration -v` — expected: FAIL, nothing exists yet.
- [x] **Step 4: Implement.** `down_revision = "b7d2f4a9c6e1"`. One `INSERT ... SELECT ... WHERE inbound_id IS NOT NULL ORDER BY id`, without ids. Cast the enum column to text *before* the `CASE` or `lower()`. Downgrade drops the table and columns (`batch_alter_table`). `sub()` uses `get_links_of_zone`, `is_shown` and `write_link`; `customer_addresses` uses `inbound.links` and `is_shown`. Text columns hold values, never enum members: `"%s"` of a member prints its name.
- [x] **Step 5: CI.** In the `migrations` job add a step that creates a database `links` and runs `MIGRATION_TEST_URL="$SERVER/links" python -m unittest tests.test_inbound_link_migration -v`.
- [x] **Step 6: Run** the two modules plus `tests.test_subscription tests.test_subscription_fingerprint tests.test_host_check tests.test_migration_heads` — expected: PASS. `black`. Commit.

### Task 2: One API

**Files:**
- Modify: `src/inbounds/{schemas,service,router,models}.py`, `src/hosts/{service,schemas}.py`, `src/__init__.py`, `docs/help/manifest.json` (drop the two `inbound_configs` entries from `pending`, once nothing is under those paths)
- Delete: `src/inbound_configs/`, and commented imports of it
- Test: `tests/test_inbounds_api.py`, `tests/test_hosts.py`

**Interfaces — consumes:** Task 1's models and `write_link`.

**Produces:**
- On `Inbound`: `protocol -> str` (`settings["protocol"]`, else `type.value`); `paused -> bool` (`missing_since` or `other_protocol` set); `x_ui_state -> str`, first match of `missing`, `other_type`, `not_read` (no settings), `off` (`settings["enable"]` false), `ok`.
- `InboundCreate {remark, host_id, key, type = vless, flow = None, enable = True}`; `InboundModify` = the same fields + `id`. `remark` must not be blank.
- `InboundResponse {id, remark, host_id, host, key, type, protocol, flow, enable, port, network, security, x_ui_state, missing_since, other_protocol, links, created_at, modified_at}`: `port`, `network` and `security` come from the saved settings and are null before the first read. No other saved value is returned.
- `InboundLinkCreate`: fields, types and defaults of today's `InboundConfigCreate`. `InboundLinkModify`: + `id`. `InboundLinkResponse`: the same fields as plain optional text, + `id, pinned, preview, created_at, modified_at`. `preview` is `write_link` for the UUID `00000000-0000-4000-8000-000000000000`, the link's own address and name; null if it cannot be written.
- `HostResponse` gains `last_contact_at`, `last_error`.
- Routes: `/inbounds/` as today; `POST /inbound-links/`, `PUT /inbound-links/{link_id}`, `POST /inbound-links/{link_id}/copy`, `DELETE /inbound-links/{link_id}`. `/inbound-configs/` is gone.

- [x] **Step 1: Tests** (`tests/test_inbounds_api.py`, calling the route functions as the other tests do):
  - a new inbound fills the old columns: `port 0`, `domain`, `request_host`, `sni`, `address`, `path` `""`, `develop` False, `security` tls; editing an old row leaves its old columns alone;
  - changing `key` or `host_id` clears `settings`, `missing_since`, `other_protocol`; changing only the name does not;
  - the same x-ui id twice on a host gives 409 on create *and* on edit, and the session still works afterwards; an unknown host gives 404 on both;
  - links: create, edit, move to another inbound, delete; copy adds " Clone", sets `develop`, stays pinned; every new link is pinned; unknown inbound or link gives 404; stored values are plain text;
  - `preview` equals the link `/sub` gives with that UUID; a link with a NULL path has a null preview and does not break the list;
  - with a Shadowsocks password in `settings`, no response contains it;
  - `q` finds an inbound by its name, its host's name, and each of a link's five searched fields, once each; `enable` and `host_id` filter; sorts `created`, `modified`, `remark` both ways, others give 400;
  - the list makes the same number of queries for 2 and for 20 inbounds (`selectinload`/`joinedload`);
  - deleting an inbound or a host deletes its links and old configs; copying a host copies its inbounds without links, as today.
- [x] **Step 2: Run** `python -m unittest tests.test_inbounds_api tests.test_hosts -v` — expected: FAIL.
- [x] **Step 3: Implement**, then `git grep -n "inbound_configs\|InboundConfig"`: only the model, its relationship, the migration tests and old revisions remain.
- [x] **Step 4: Run** the tests again, plus `python scripts/check_help.py --base origin/main` — expected: PASS. `black`. Commit.

### Task 3: Refresh from x-ui, and pause

**Files:**
- Create: `src/inbounds/refresh.py`, `tests/test_inbound_refresh.py`
- Modify: `src/middleware/x_ui.py`, `src/middleware/router.py`, `src/hosts/router.py`, `src/hosts/check.py`, `src/jobs/account_jobs.py`; tests that mock the client or call these routes

**Interfaces — consumes:** Task 2's `protocol`, `paused`; `read_inbound`, `UnreadableInbound`; `XUI(host, timeout=)`, `list_inbounds(timeout=)`.

**Produces:**
- `MHSANAEI.get_inbound(inbound_id) -> Optional[dict]`: the whole reply object, None on any failure. `MHSANAEI.clients_in(obj) -> List[dict]`, static; `get_inbound_clients` uses both and behaves as today.
- `src/inbounds/refresh.py`:
  - `apply_reply(db, db_inbound, obj) -> bool` — saves what changed; True when jobs may change accounts on this inbound.
  - `apply_list(db, db_inbounds, items) -> None` — `apply_reply` for each found id; an id that is not in the list gets `missing_since` now, unless already set.
  - `record_contact(db, host_id, error: Optional[str]) -> None` — None sets `last_contact_at` and clears `last_error`; a text sets only `last_error`.
  - `refresh_host(db, db_host) -> Optional[str]` — sign in with the bounded client (4 s a request), one list (10 s), `apply_list` on *all* inbounds of the host, `record_contact`; returns the error text.
- `check_host(conn, selected, addresses, on_list=None)`: `on_list(items)` is called once after the last step, only when the list was read.
- `POST /middleware/hosts/{host_id}/refresh` returns `HostResponse`, with `last_error` set when it failed.

Rules of `apply_reply`:
- Decide first, then write. Saved settings exist and x-ui's protocol differs: keep the saved copy, set `other_protocol`, return False. Otherwise save the parameters, clear `missing_since` and `other_protocol`, return True. The first read always takes over x-ui's protocol and never pauses.
- An unreadable reply or a failed save changes nothing, is logged without its content (inbound id and error class), rolls back, and returns the decision so far (`not paused` when unreadable).
- The write is one UPDATE with `WHERE id, key, host_id` that sets `modified_at` to its own column. No row matched (edited or deleted meanwhile): return False.

- [x] **Step 1: Tests** (`tests/test_inbound_refresh.py`):
  - refresh: settings saved; a second equal reply sends no UPDATE; changed port is saved; `modified_at` of inbound and host never moves; a reply with `privateKey`, `clients` and `decryption` saves none of them;
  - protocol: typed `vless` and x-ui `trojan` on the first read gives True and `protocol == "trojan"`; a later `vmess` gives False, keeps the saved copy, sets `other_protocol`; back to `trojan` clears it; after a change of `key` the next reply is a first read;
  - `sync_new_accounts`: adds with x-ui's protocol; other protocol adds nothing; get fails and the list lacks the id: marked missing, nothing added; the list has the id, or fails: not marked; at most one list request per host and run, also when it fails; one inbound's broken reply or failed save does not stop the next inbound;
  - `clean_up_inbounds`: with another protocol in *its own* reply, no update, enable, disable or delete, although the saved flag was not set yet;
  - `delete_client_in_all_inbounds` and `update_client_in_all_inbounds` skip a paused inbound; `sync_accounts_traffic` still counts on it;
  - last contact: set when any inbound or the list was read; a refused sign-in saves its fixed text; any other error saves "x-ui did not answer." and never the exception's text (test with a token in the text); an off host is not contacted by the jobs;
  - `refresh_host`: off inbounds are refreshed too; an empty list marks all missing; a failed list changes no inbound;
  - routes: refresh gives 404 for an unknown host; the saved-host check refreshes, the unsaved-host check writes nothing; saving a host answers without waiting (a `BackgroundTasks` task with its own session, only when the host is on) and a failing refresh does not fail the save.
- [x] **Step 2: Run** `python -m unittest tests.test_inbound_refresh -v` — expected: FAIL.
- [x] **Step 3: Implement.** Jobs pass `inbound.protocol` where they passed `inbound.type`.
- [x] **Step 4: Run** that module plus `tests.test_x_ui_api tests.test_host_check tests.test_hosts tests.test_phase3_jobs` and every other test that touches `account_jobs` — expected: PASS. `black`. Commit.

### Task 4: One page

**Files:**
- Modify: `panel/src/pages/inbounds/{index,columns}.js`, `panel/src/pages/inbounds/add_edit/AddEdit.js`, `panel/src/pages/hosts/{index,columns}.js`, `panel/src/routes/index.js`, `panel/src/layout/MenuConfig.js` + test, `panel/src/components/httpService/api.js` (`inboundLinks: 'inbound-links'` replaces `inboundConfigs`)
- Create: `panel/src/pages/inbounds/state.js`, `panel/src/pages/inbounds/links/index.js` (dialog), `panel/src/pages/inbounds/links/AddEdit.js`, `panel/src/pages/inbounds/inbounds.test.js`
- Delete: `panel/src/pages/inbounds_configs/`, `panel/src/hooks/useInboundConfigs.js`, `panel/src/services/inboundConfigsService.js`

**Interfaces — consumes:** Task 2's responses, Task 3's refresh route.

**Produces:** `inboundState(row) -> {text, color, note}` and `hostContact(host) -> {text, color, note}` in `state.js`.

| Case, first match | Text | Colour | Note |
|---|---|---|---|
| host off | Host is off | default | |
| `missing` | Missing in x-ui | error | Not found since (time). Accounts are not changed. |
| `other_type` | Other type in x-ui | error | x-ui now has (type) under this id. Accounts are not changed. If the inbound has another ID in x-ui now, edit the ID here. Removing it also deletes its links. |
| host `last_error` | Not reached | warning | since (last contact), and the error |
| `not_read` | Not read yet | default | |
| `off` | Off in x-ui | warning | |
| `ok` | OK | success | when `type` differs from `protocol`: Entered as (type), x-ui says (protocol). |

`hostContact`: never → "Never"; error → "Not reached since (time)" with the error as note; otherwise the age, "1 min ago". Server times are UTC without a zone: use the helper the panel has for this.

- Inbounds columns: name, host, type + network + security (badges), port, accounts on/off, x-ui state, links ("3", or "2 of 3 shown"), modified. Row actions: Links, Edit, Delete clients, Delete. Search, host filter, status filter; sort by name, created, modified.
- Inbound form: name, host, x-ui id, flow, accounts on; type only while `x_ui_state` is `not_read` or on create.
- Links dialog, titled with host and inbound: each link's name, address:port, network, security, shown / test only, and its `preview` with a copy button; actions Edit, Copy (duplicate), Delete; "New link". A link whose `type` is not `vless` says "Does not work today: sent to customers as VLESS." The form has every field of today's config form, `domain` labelled "Search label", and the inbound (so a link can be moved).
- After a link changes, the row in the table shows it without a page reload.
- "Delete clients" shows the message when the answer has `result: "ERROR"`, and keeps the dialog open.
- Hosts: a "Last contact" column and a "Refresh" action; a failed refresh shows `last_error`.
- `/inbounds/configs` redirects to `/inbounds`; the menu has only Inbounds.

- [x] **Step 1: Tests** (`inbounds.test.js`, in the style of `hosts.test.js`): every row of the state table; `hostContact` for never, now, an hour ago, error; the inbound form sends exactly its own fields; type is hidden after the first read; link create, edit (exactly its own fields), copy, delete; copying the preview; the VLESS warning; the row's link count after a change; delete clients with an ERROR answer; host refresh with and without an error; the redirect and the menu.
- [x] **Step 2: Run** (in `panel/`) `CI=true npx react-scripts test --watchAll=false --testMatch "**/src/**/*.test.js"` — expected: the new tests FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** the tests and `node scripts/copy-help.js && CI=true npx react-scripts build` — expected: PASS, no warnings. Commit.

### Task 5: Proof and records

- [x] **Step 1: Old answers.** From an export of `1ead9cf`, fill a SQLite file with the old schema and record the real `/sub` answer (body and headers) of every zone for all options, link states and two user agents. Run only the new revision on it, then ask the new code for the same answers. Expected: identical.
- [x] **Step 2:** Merge `origin/main`. Run every backend and panel test, the build, `black --check`, the help check. Look at the page in a browser on desktop and phone widths, with made-up data.
- [x] **Step 3:** Security review of the whole branch.
- [x] **Step 4:** Update `docs/ROADMAP.md` (phase 2) and add "Notes for later phases" here. Commit.

**Not verified locally:** PostgreSQL. The new CI step converts real enum rows there; until it has run, the upgrade is not proven on PostgreSQL.

## Release notes

- Compare `scripts/subscription_fingerprint.py` before and after the upgrade. The image does not contain it. Copy it to the server, then run it with `docker cp subscription_fingerprint.py elora-elora-1:/app/docker/` and `docker exec elora-elora-1 python docker/subscription_fingerprint.py`; after the upgrade, copy it in again. Links with exactly the same name had no fixed order; they are now ordered by id, so these may change places once.
- `elora update` stops Elora during the database change and returns to the old version if it fails.
- Inbound Configs are now "Links" inside Inbounds; the old address redirects. Reload panel tabs that were open during the update.
- API: `/api/inbound-configs/` is replaced by `/api/inbound-links/`, for owners only. `/api/inbounds/` no longer takes or returns `domain`, `address`, `sni`, `request_host`, `path` and `develop`; `port`, `network` and `security` come from x-ui.
- Configs without an inbound are not copied. The migration logs their number; the old rows stay in the old table.
- Accounts of an inbound that x-ui no longer has, or that has another type there, are not changed until it is back. Customers keep its links.
- Going back a version: links added or edited in the new version are missing or old there, and configs edited there are not copied when upgrading again.

## Notes for later phases

**Before phase 3 is released**
- Owner decision: the jobs, a host refresh and saving a host follow up to three redirects of an x-ui server, so a hostile server can steer requests to an internal address.
- The traffic job finds an account by email only: check that its zone is the host's zone. Its `except` needs a rollback.
- The jobs' x-ui client has no total time or size limit, so one slow server can hold up all hosts.
- `/sub/{uuid}?resolve=true&address=` resolves any name a caller gives.
- Older log lines in `x_ui.py` and `sync_accounts_traffic` print raw errors.

**Phase 3**
- The notes of phase 1 about x-ui's normalisation, `/inbounds/options` and mixed sign-ins still apply; no link reads the saved settings yet.
- Check whether `/inbounds/list` and `/inbounds/get/{id}` both give `fallbackParent`; if not, `internal_only` is rewritten on each refresh.
- Settings hold the passwords that later links need (Shadowsocks 2022, Hysteria, HTTP, Mixed). Never return or log them.

**Phase 4**
- "Delete clients" also works on a paused inbound; decide whether the new host page should refuse it.
- A link saved while its inbound is deleted gives a 500.
