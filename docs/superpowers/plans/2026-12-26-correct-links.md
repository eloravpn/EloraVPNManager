# Correct Links Implementation Plan (phase 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A link follows x-ui unless a field is filled in, and is written correctly for VLESS, VMess, Trojan and Shadowsocks. An admin switches old links over, one or a whole host, after seeing old and new side by side.

**Architecture:** `src/utils/xray.py` stays the writer of pinned links, untouched. A new pure module `src/inbounds/writer.py` writes the others from the saved x-ui settings plus the link's own values. `src/inbounds/links.py` is the only place that chooses between them; `/sub`, the preview, the host check and the switch all go through it.

**Tech Stack:** Python 3.13, FastAPI 0.125, Pydantic v1, SQLAlchemy 2.0; React 18, MUI 5, Formik, Yup.

**Spec:** [2026-12-24-merged-inbounds-design.md](../specs/2026-12-24-merged-inbounds-design.md)

## Global Constraints

- A pinned link's text stays the same byte for byte. Never edit `src/utils/xray.py`, `tests/test_inbound_links.py`'s frozen copy, or a committed Alembic revision.
- Blank (NULL) means "follow x-ui". Following links have `pinned = False`.
- 3x-ui v3.13.0 is the reference for formats. It is GPL-3.0: never copy its code or its examples here; write our own with `example.com` names and made-up keys.
- `Inbound.settings` holds passwords. Never return it, log it or search it as a whole; use named fields only.
- Log a broken link by its id and the error's type, never its values.
- `plain`, `resolve`, `develop`, `address`, `q`, `info`, `size`, the headers, the status row and the browser page do not change.
- No `match`, no `X | Y` types; Pydantic v1 (`.dict()`, `class Config`). Black 26.10.1.
- No schema change: every `inbound_link` column that must hold NULL already can.
- Help in `docs/help/en` and `docs/help/fa` changes in the same pull request.

## Decisions

- **`internal_only`** follows the listen address only. x-ui rewrites a fallback child's link only when it listens internally, and `/inbounds/get/{id}` never returns `fallbackParent` while `/inbounds/list` does, so that field would switch links on and off.
- **`udpHop` and `xdns` upgrades** are not ported: x-ui does them once in its own database, not when it writes a link. Everything x-ui does at link time is ported, in the writer, so rows saved by phase 2 work without a new read.
- **Redirects:** the x-ui client follows one only to the same scheme, host and port. Anything else ends with the existing "redirect" message.
- **Rolling back** from this phase to phase 2 alone is not supported once a following link exists (phase 2's `/sub` fails on a blank network). Phases 1 to 6 are released together, and v1.30.0 reads the old table, which still works.
- **Left for phase 4:** "Address for customer links" of a host. **Phase 5:** Shadowsocks 2022.

## Review Focus

1. A CDN in front: the link says TLS while x-ui says no security. A TLS link with the link's own SNI, host, port and address is written; x-ui's REALITY values never leak into it.
2. An inbound that was never read, or a type without a writer: that link is left out, and the customer still gets the others.
3. A value from x-ui with `#`, `&`, `%`, spaces, Persian letters or an IPv6 address: it is encoded and reads back the same.
4. x-ui stops answering, or the inbound disappears: following links keep the last good copy.
5. The admin confirms a switch, but x-ui's values changed meanwhile: 409, nothing is saved.

---

### Task 1: Reading x-ui safely enough to write links from it

**Files:** Modify `src/inbounds/remote.py`, `src/inbounds/refresh.py`, `src/middleware/x_ui.py`, `src/jobs/account_jobs.py`, `src/hosts/check.py` (only if a redirect message needs it). Test: `tests/test_remote_inbound.py`, `tests/test_inbound_refresh.py`, `tests/test_host_check.py`, `tests/test_x_ui_api.py`.

**Interfaces — produces:**
- `MHSANAEI.list_options(timeout: Optional[float] = None) -> Optional[List[Dict[str, Any]]]`: `GET /inbounds/options`, `None` on any failure, like `list_inbounds`.
- `apply_reply(db, db_inbound, obj, option: Optional[dict] = None) -> bool` and `apply_list(db, db_inbounds, items, options: Optional[list] = None) -> None`.

- [ ] Tests first:
  - `test_a_fallback_child_with_a_public_address_is_not_internal`: `fallbackParent` set, `listen` "" → `internal_only` False. With `listen` "127.0.0.1" → True.
  - `test_an_inbound_on_a_node_gets_the_nodes_address`: item has `nodeId: 2`, option has `nodeAddress: "node.example.com"` → saved `address` is that.
  - `test_the_node_address_stays_when_options_fail`: the second read has no option → `address` keeps the last value. Without `nodeId` the address is always the newly read one.
  - `test_options_are_asked_once_per_host_and_only_for_nodes`: two inbounds on nodes → one call in `sync_new_accounts`; no `nodeId` → no call. The cleanup job never asks.
  - `test_a_redirect_to_another_server_is_refused`: 302/307 to another host, another port, or https → http raises/returns the "redirect" kind for the jobs' client and the bounded one, and the second server sees no request. `test_a_redirect_on_the_same_server_still_works`.
- [ ] Implement. Redirects: a `requests.Session` subclass in `x_ui.py` that overrides `get_redirect_target(resp)` and raises `XUIAuthenticationError(SIGN_IN_MESSAGES["redirect"], "redirect")` for another origin. Default ports count as equal to explicit ones.
- [ ] Run these test files and commit: one commit for reading, one for redirects.

### Task 2: The writer

**Files:** Create `src/inbounds/writer.py`, `tests/test_link_writer.py`. No database, no imports from `models.py`.

**Interfaces — produces:**
```python
class NoLink(ValueError): ...      # str(error) is a fixed text that an admin may read

class Own(NamedTuple):             # the link's own values; None = follow x-ui
    address: Optional[str] = None; port: Optional[int] = None
    security: Optional[str] = None; network: Optional[str] = None
    sni: Optional[str] = None; host: Optional[str] = None; path: Optional[str] = None
    fingerprint: Optional[str] = None; alpns: Optional[List[str]] = None
    pbk: Optional[str] = None; sid: Optional[str] = None; spx: Optional[str] = None

FINGERPRINTS, NETWORKS, SECURITIES   # tuples of text, also used by the schema
def defaults(params: dict, host_address: str) -> dict   # what each blank field of Own means now
def write(params: dict, own: Own, *, host_address: str, uuid: str, flow: Optional[str], name: str) -> str
```
`NETWORKS = ("tcp","ws","grpc","kcp","httpupgrade","xhttp")`, `SECURITIES = ("none","tls","reality")`, `FINGERPRINTS = ("none","chrome","firefox","safari","ios","android","edge","360","qq","random","randomized","randomizednoalpn","unsafe")`.

**Rules (x-ui's format):**
- Address: own, then `params["address"]`, then `host_address`. Port: own, then `params["port"]`. `internal_only` without both own address and own port → `NoLink`; `defaults` gives `None` for both.
- URL links: `scheme://user@host:port?params#name`. Params sorted by key, values as Go's `QueryEscape` (`quote_plus`, `safe=""`), the name with `%20`. IPv6 in brackets.
- User part: VLESS and Trojan the UUID, percent-encoded. Shadowsocks: base64url without `=` of `method:uuid`; the password is the UUID.
- Always `type`. VLESS: `encryption` (default `none`). `security` for VLESS and Trojan always; for Shadowsocks only `tls`.
- Transport: tcp with an http header → `headerType=http`, `path`, `host`; ws, httpupgrade → `path`, `host`; grpc → `serviceName`, `authority`, `mode=multi`; kcp → `headerType`, `seed`, `mtu`, `tti`; xhttp → `path`, `host`, `mode`, `x_padding_bytes` (from `extra.xPaddingBytes`), `extra` as compact JSON. Empty values are left out. Own `path` and `host` count only for tcp-with-header, ws, httpupgrade, xhttp. Another own network drops x-ui's transport values and uses own path and host only.
- TLS: `sni`, `fp`, `alpn` (comma), `ech`, `vcn`, `pcs` (comma), `cs`; `cs` without a fingerprint → `fp=unsafe`. REALITY: `sni`, `pbk`, `sid`, `fp`, `pqv`, `spx`; VLESS also `support-x25519mlkem768=true`. Without a public key → `NoLink`.
- `spx` from x-ui's value `seed`: `"/" + sha256(seed + "|" + uuid).hexdigest()[:15]`, plus the seed's `?query` when it has one. An own `spx` is used as it is. (x-ui hashes its own subscription ID instead of the UUID; any path works.)
- Another own security drops x-ui's values of the old one. An own fingerprint `none` leaves `fp` out, also with `cs`.
- `flow` for VLESS: tcp with tls or reality, or `encryption` set; Trojan: tcp with reality; never for others.
- Shadowsocks on tcp with an http header: no `type`, `headerType`, `host`, `path`; instead `plugin=obfs-local;obfs=http;obfs-host=<host>`.
- VMess: `vmess://` + standard base64 of JSON with sorted keys: `v` "2", `add`, `port` (number), `id`, `net`, `type`, `tls`, `scy` "auto", `ps`, and the same transport, TLS and REALITY values by the same names. tcp: `type` is the header type, else "none". kcp: `type` header, `path` seed. grpc: `path` service name, `type` "multi" when set. xhttp: `type` and `mode` the mode (default `auto`), the `extra` fields flat in the object.
- `fm`: compact JSON of `finalmask` with sorted keys, left out when it holds nothing. First: for a tcp `fragment`, `length` and `delay` get the last of `lengths` and `delays`; in udp keep at most one of `turn`/`udphop` (`turn` wins, else the last `udphop`), as the last entry. Congestion `brutal` becomes `bbr` in `quicParams` with xhttp and in `xdns` resolvers' `quicConfig`. `scMaxEachPostBytes` ranges that start below 1 start at 1, or go when they end below 1. Also inside `downloadSettings`. Never change the given `params`.
- `NoLink`, each with its own text: other types; `xdrive` or an unknown transport; Shadowsocks with `2022` methods; Shadowsocks with REALITY; no address or port 0; a control character or lone surrogate in any value.

- [ ] Tests first, as fixed examples: the whole expected text of a link written out by hand, for each of the 4 types × each of the 6 networks that x-ui allows (no-security), plus tls and reality for each type. Then one test for each rule above, the five of Review Focus 1 and 3, and `test_params_are_not_changed`.
- [ ] Implement, run `python -m unittest tests.test_link_writer`, commit.
- [ ] Controller only: compare with x-ui's own examples outside the repository, ignoring empty params.

### Task 3: Links follow x-ui

**Files:** Modify `src/inbounds/links.py`, `models.py`, `schemas.py`, `service.py`, `router.py`, `src/subscription/router.py`, `src/hosts/check.py`. Test: `tests/test_inbound_links.py`, `test_inbounds_api.py`, `test_host_check.py`, `test_route_access.py`; new `tests/test_following_links.py`.

**Interfaces — produces (in `links.py`):**
```python
def name_of(link) -> str                      # own name, or the inbound's when following and blank
def address_of(link) -> str; def port_of(link) -> Optional[int]; def network_of(link) -> Optional[str]
def write_link(link, uuid, address, remark) -> str    # raises ValueError (NoLink is one)
def problem_of(link) -> Optional[str]         # NoLink's text, "Not read from x-ui yet.", or None; pinned: None if it can be written
```
- `InboundLink.preview` and a new property `problem` use them. `InboundLinkResponse` gets `problem`. `InboundResponse` gets `link_defaults: Optional[LinkDefaults]` (remark, address, port, security, network, sni, host, path, finger_print, alpns, pbk, sid, `internal_only`), an allow-list; `None` before the first read.

**Rules:**
- `is_shown`: a following link is hidden while x-ui has the inbound off (`settings["enable"]` false). A missing or other-type inbound changes nothing: the last copy counts.
- Order: a pinned link by its own `remark` exactly as today; a following one by `coalesce(nullif(remark, ''), inbound.remark)`; then the id. In SQL.
- `q`: today's `ilike` columns, plus for a following link's blank field: the inbound's name, `settings.address` (or the host's `domain`, then `ip`), `settings.tls.sni`, `settings.reality.sni`, `settings.transport.host`. JSON paths, never the whole column.
- `/sub`: a link that cannot be written is left out and logged as `Link {id} was left out: {type}`. That covers pinned links too, which today answer 500. `resolve` uses the effective address and name; `address=` still wins.
- `customer_addresses` uses the effective values; links without address or port are left out.
- API: `POST /inbound-links/` always makes a following link. Every field is optional except `inbound_id`; `""` and `[]` become NULL; `security`, `network`, `finger_print` come from the writer's tuples; port 1 to 65535; `type` is ignored. `PUT` on a pinned link still checks today's rules (`PinnedLink`, the old schema) and answers 422 otherwise; it never changes `pinned`. A following link that would be shown on an `internal_only` inbound without address and port → 400.
- `copy_link` keeps `pinned` and the NULLs of a following link; its name becomes `name_of(link)[:…] + " Clone"`.
- `create_inbound` also adds one blank following link. On an internal-only inbound it writes nothing until address and port are set.

- [ ] Tests first: one per rule, including `test_a_broken_link_does_not_stop_the_others`, `test_pinned_links_ignore_x_ui` (settings present, off, missing), `test_order_mixes_pinned_and_following_names`, `test_q_never_matches_a_password`, `test_settings_never_reach_an_answer` (planted secrets), `test_following_links_keep_the_last_copy`.
- [ ] Implement, run the listed files, commit.

### Task 4: Switch to x-ui

**Files:** Create `src/inbounds/switch.py`, `tests/test_link_switch.py`. Modify `router.py`, `schemas.py`, `tests/test_route_access.py`.

**Interfaces — produces:**
- `GET /inbound-links/switch?link_id=` or `?host_id=` (exactly one, else 400; unknown → 404) → `{"links": [{"id", "name", "inbound", "old", "new", "problem", "kept": {field: value}}]}`, pinned links only. `old` and `new` are sample links with `PREVIEW_UUID`; `new` is null when `problem` is set.
- `POST /inbound-links/switch` with `{"links": [{"id", "new"}]}` (1 to 500) → `{"switched": n}`. Rows are read with `with_for_update`, computed again, and any difference from `new`, a problem, or a link that is gone or already following → 409 and nothing is saved. One transaction. Both owner-only.

**Rules (`switched(link) -> dict` of new column values, pure):**
- A value equal to `defaults` becomes NULL. Only what the old link delivered is kept: `path` and `host` only for a network that uses them, `pbk`, `sid`, `spx` only with REALITY, `splithttp` counts as `xhttp`, `http` (the old h2 network) becomes blank, `type` becomes NULL. `spx` equal to x-ui's own value becomes NULL. An old fingerprint `none` stays `none` when x-ui has one, else NULL. No ALPN follows x-ui.
- Address and port are never blanked on an `internal_only` inbound.
- `domain`, `enable`, `develop` stay. `remark` equal to the inbound's becomes NULL.
- Never read, paused, or a type without a writer → `problem`.

- [ ] Tests first: one per rule; `test_a_switched_link_equals_the_preview`; `test_a_change_in_between_saves_nothing`; `test_one_bad_link_saves_none`; `test_values_of_an_old_correct_link_survive` (old VLESS ws+tls link on a matching inbound: same address, port, sni, host, path after the switch).
- [ ] Implement, run, commit.

### Task 5: The panel

**Files:** Modify `panel/src/pages/inbounds/links/AddEdit.js`, `links/index.js`, `state.js`, `index.js`, the hosts page (one "Switch links to x-ui" action), `testing/data.js`. Create `links/FollowForm.js`, `links/Switch.js`. Test: `links/form.test.js`, `links/links.test.js`, `state.test.js`, new `links/switch.test.js`.

- A pinned link opens today's form, unchanged. A new or following link opens `FollowForm`: name, address, port, security, SNI, request host, path, fingerprint, ALPN, shown, test only, search label. Each blank field shows `link_defaults`' value as placeholder "From x-ui: …". Only fields that the type uses: SNI, fingerprint and ALPN not with security none, ALPN not with REALITY, request host and path only for tcp with a header, ws, httpupgrade, xhttp. Network, public key, short ID and SpiderX show only when set. Values that are hidden are still sent back.
- The list line uses the link's value, else `link_defaults`. `problem` replaces the red texts. A pinned link has a "Fixed values" chip and a "Switch to x-ui" button; the VLESS warning stays for pinned links only.
- `linkState`: a following link on an inbound that is off in x-ui → "Not shown: off in x-ui".
- `Switch.js`: a dialog for one link or a whole host: old and new under each other, what stays as own value, links with a problem listed with the reason and not sent. "Switch N links" sends the shown `new` texts. On 409 it loads again and says "Something changed. Check the links again."
- [ ] Tests first for each of these, then implement, `yarn test`, `CI=true yarn build`, commit.

### Task 6: Help, whole review, pull request

- [ ] `docs/help/en` and `fa`: `reference/inbounds.md` (link fields, blank = x-ui, fixed links, switch, problems), `reference/subscription-link.md`, `concepts/servers-and-configs.md`, `how-to/add-a-server.md`, `reference/hosts.md` (redirects, switch action); a new how-to "Let old links follow x-ui" with a manifest entry.
- [ ] `python scripts/check_help.py --base origin/main`, all backend and panel tests, build, black.
- [ ] Whole-branch review and `backend-design:security-reviewer`; fix; push; pull request.
