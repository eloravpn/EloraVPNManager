# Implementation Plan: In-App Subscription Traffic Usage & End-of-Service Display

**Source PRD**: `.claude/prds/subscription-usage-expiry-display.prd.md`  
**Covers**: Milestone 1 (Standard Subscription Metadata) & Milestone 2 (Compact Persian Legacy Status Config)

---

## Architecture Overview

Keep the FastAPI router thin and isolate all subscription metadata, client detection, and compact Persian status formatting inside a dedicated, side-effect-free service module:

- **`src/subscription/service.py`** *(new)* — Pure business logic for:
  1. Building standard HTTP subscription headers (`Subscription-Userinfo`, `Profile-Title`, `Content-Disposition`, `Profile-Update-Interval`, optional `Support-Url` / `Profile-Web-Page-Url`).
  2. Detecting modern vs. legacy VPN clients from the `User-Agent` header (including version-aware `v2rayNG` handling).
  3. Formatting the ultra-compact Persian status remark (with Jalali date via existing `persiantools` + `pytz`) and generating a non-routable top-of-list `vless://` info node for legacy clients.
- **`src/config.py`** *(edit)* — Add optional subscription settings (`SUBSCRIPTION_PROFILE_UPDATE_INTERVAL`, `SUBSCRIPTION_SUPPORT_URL`).
- **`src/subscription/router.py`** *(edit)* — Read `Request` headers, attach standard metadata headers to `PlainTextResponse`, and prepend the legacy status config **only** when the client is detected as legacy (with optional `?info=true|false` override for testing).
- **`tests/test_subscription.py`** *(new)* — Comprehensive `unittest` suite covering headers, UA detection, Persian formatting, special account states, and mobile-width length constraints.

---

## Step-by-Step Implementation

### Phase 1: Configuration (`src/config.py`)
1. Add:
   - `SUBSCRIPTION_PROFILE_UPDATE_INTERVAL = get_setting("SUBSCRIPTION_PROFILE_UPDATE_INTERVAL", cast=int, default=12)`
   - `SUBSCRIPTION_SUPPORT_URL = get_setting("SUBSCRIPTION_SUPPORT_URL", default="")`
2. If `SUBSCRIPTION_SUPPORT_URL` is empty and `BOT_USER_NAME` is configured, derive `https://t.me/{BOT_USER_NAME.lstrip('@')}` as fallback.

### Phase 2: Subscription Metadata & Legacy Status Service (`src/subscription/service.py`)

#### 2.1 Modern vs. Legacy Client Detection
Implement `supports_subscription_headers(user_agent: Optional[str]) -> bool`:
- **Modern clients (returns `True`)**: case-insensitive match for `v2box`, `happ`, `streisand`, `hiddify`, `shadowrocket`, `v2raytun`, `karing`, `sing-box`, `sfa`, `sfi`, `sfm`, `clash`, `mihomo`, `stash`, `loon`, `quantumult`, `nekobox`, `nekoray`, `v2rayn` (desktop, distinct from `v2rayng`).
- **Version-aware `v2rayNG`**: parse `v2rayng/<major>.<minor>.<patch>` — return `True` if version `>= (1, 8, 18)`, otherwise `False` (legacy).
- **Unknown / empty `User-Agent`**: return `False` (safe fallback so unrecognized legacy clients still see status).

#### 2.2 Standard Subscription Headers
Implement `build_subscription_headers(account: Account) -> dict[str, str]`:
- **`Subscription-Userinfo`**:
  - `upload=0; download={used}; total={total}; expire={expire}`
  - `used`: `max(0, int(account.used_traffic or 0))`
  - `total`: `int(account.data_limit)` if `account.data_limit and account.data_limit > 0` else `0`
  - `expire`: UTC Unix timestamp (`int`) from `account.expired_at` (normalizing naive `datetime` as `timezone.utc`) if set, else `0`.
- **`Profile-Title`**:
  - Title priority: `account.user_title` → `account.service_title` → `account.email`.
  - Encoded as `base64:{urlsafe/standard_b64}` for full UTF-8 / Persian / emoji compatibility across Happ, V2Box, Streisand, and modern v2rayNG.
- **`Content-Disposition`**:
  - `attachment; filename*=UTF-8''{url_encoded_title}` (with safe ASCII fallback).
- **`Profile-Update-Interval`**:
  - `str(config.SUBSCRIPTION_PROFILE_UPDATE_INTERVAL)` (default `"12"` hours).
- **`Support-Url` & `Profile-Web-Page-Url`**:
  - Included only when a non-empty URL is resolved.

#### 2.3 Ultra-Compact Persian Legacy Status Config
Implement `format_traffic_compact(used_bytes: int, limit_bytes: Optional[int]) -> str`:
- Format bytes concisely: `< 1 GB` → `512M` (or `0`), `>= 1 GB` → `12.5G` (strip trailing `.0`, e.g., `50G`).
- When both `used` and `limit` share the same unit (e.g., both GB), collapse unit once: `12.5/50G`; otherwise `512M/50G`.
- Unlimited (`limit <= 0` or `None`): `{used}/∞` (e.g., `12.5G/∞`).

Implement `format_jalali_short(dt_utc: datetime, now_utc: datetime) -> str`:
- Convert to `Asia/Tehran` via `persiantools.jdatetime.JalaliDateTime.fromtimestamp(ts, pytz.timezone("Asia/Tehran"))`.
- If same Jalali year as `now`: `MM/DD` (e.g., `09/20`); if different year: `YY/MM/DD` (e.g., `06/01/15`).

Implement `build_legacy_status_remark(account: Account, now: Optional[datetime] = None) -> str`:
- Priority order for special states (all designed to stay ≤ ~32 chars for 360px mobile screens):
  1. **Disabled** (`not account.enable`): `⛔ غیرفعال | {traffic}`
  2. **Expired** (`expired_at <= now`): `⛔ منقضی ({jalali}) | {traffic}`
  3. **Traffic depleted** (`data_limit > 0 and used_traffic >= data_limit`): `⛔ اتمام حجم ({traffic})`
  4. **Active, no expiry** (`expired_at is None`): `📊 {traffic} | ⏳ نامحدود`
  5. **Active, normal**:
     - `days_left = ceil((expired_at - now) / 1 day)` (if `< 24h`: `<1روز`, else `{days_left}روز`)
     - `📊 {traffic} | ⏳ {days_str} ({jalali})`
     - Example: `📊 12.5/50G | ⏳ 14روز (09/20)`

Implement `build_legacy_status_link(account: Account, now: Optional[datetime] = None) -> str`:
- Return non-routable dummy VLESS URI:
  `vless://00000000-0000-0000-0000-000000000000@127.0.0.1:443?encryption=none&security=none&type=tcp#{quote(remark)}`

### Phase 3: Router Integration (`src/subscription/router.py`)
1. Add `request: Request` and optional `info: Optional[bool] = None` parameters to `GET /sub/{uuid}`.
2. Compute `headers = build_subscription_headers(db_account)`.
3. Determine `show_legacy_info`:
   - If `info is not None`: use `info`.
   - Else: `not supports_subscription_headers(request.headers.get("user-agent"))`.
4. If `show_legacy_info`: prepend `build_legacy_status_link(db_account)` at the top of `rows` before joining/base64-encoding.
5. Return `PlainTextResponse(content=payload, headers=headers)` (preserving existing `plain=True|False` behavior).

### Phase 4: Verification & Testing (`tests/test_subscription.py`)
1. Write unit tests using Python's built-in `unittest` (no new dependencies needed) covering:
   - Header generation (normal, unlimited traffic, no expiry, Persian `Profile-Title` base64 encoding, `Support-Url`, UTC timestamp correctness).
   - User-Agent detection matrix (V2Box, Happ, Streisand, Hiddify, v2rayNG `1.9.0` vs `1.8.5` vs bare `v2rayNG`, empty UA).
   - Legacy status remark & link generation for all 5 states (active, unlimited traffic, unlimited time, expired, depleted, disabled) + `<1 day` boundary + compact length check (`<= 35` chars).
   - Endpoint behavior via FastAPI / router function call verifying headers and top-node presence/absence for modern vs. legacy clients and `?info=` override.
2. Run `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.

---

## Risks & Mitigations
- **Timezone drift on `expired_at`**: Naive datetimes in Python `.timestamp()` use local OS TZ. Mitigated by explicitly normalizing naive `expired_at` with `timezone.utc`.
- **Client User-Agent variations**: Real-world apps occasionally change UA strings. Mitigated by keeping the modern-client list centralized in `src/subscription/service.py` and providing `?info=true|false` for quick diagnostics.
- **No external dependency additions**: Reuses existing `persiantools`, `pytz`, `fastapi`, and stdlib `base64`/`urllib.parse`/`unittest`.
