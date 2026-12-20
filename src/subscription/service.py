import base64
import html
import io
import math
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import qrcode

from src import config

# Clients known to natively parse and display Subscription-Userinfo headers.
_MODERN_CLIENT_TOKENS = (
    "v2box",
    "happ",
    "streisand",
    "hiddify",
    "shadowrocket",
    "v2raytun",
    "karing",
    "sing-box",
    "sfa/",
    "sfi/",
    "sfm/",
    "clash",
    "mihomo",
    "stash",
    "loon",
    "quantumult",
    "nekobox",
    "flclash",
)

# v2rayNG added Subscription-Userinfo support in 1.8.18.
_V2RAYNG_MIN_MODERN_VERSION: Tuple[int, int, int] = (1, 8, 18)
_V2RAYNG_VERSION_RE = re.compile(r"v2rayng/(\d+)\.(\d+)(?:\.(\d+))?", re.IGNORECASE)

_BYTES_IN_MB = 1024**2
_BYTES_IN_GB = 1024**3
_LRM = "\u200e"  # Left-to-Right Mark to isolate RTL Persian runs in LTR client lists.


def supports_subscription_headers(user_agent: Optional[str]) -> bool:
    """Return True if the client User-Agent natively renders Subscription-Userinfo."""
    if not user_agent:
        return False

    ua = user_agent.strip().lower()
    if not ua:
        return False

    # Version-aware check for v2rayNG before generic token checks.
    if "v2rayng" in ua:
        match = _V2RAYNG_VERSION_RE.search(ua)
        if not match:
            return False
        major = int(match.group(1))
        minor = int(match.group(2))
        patch = int(match.group(3) or 0)
        return (major, minor, patch) >= _V2RAYNG_MIN_MODERN_VERSION

    if any(token in ua for token in _MODERN_CLIENT_TOKENS):
        return True

    return False


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_profile_title(account) -> str:
    for candidate in (
        getattr(account, "user_title", None),
        getattr(account, "service_title", None),
        getattr(account, "email", None),
    ):
        if candidate and str(candidate).strip():
            return str(candidate).strip()
    return "VPN"


def _sanitize_header_value(value: str) -> str:
    return value.replace("\r", "").replace("\n", "").strip()


def _resolve_support_url() -> str:
    support_url = _sanitize_header_value(str(config.SUBSCRIPTION_SUPPORT_URL or ""))
    if support_url:
        if support_url.lower().startswith(("http://", "https://")):
            return support_url
        return ""
    bot_username = _sanitize_header_value(str(config.BOT_USER_NAME or "")).lstrip("@")
    if bot_username and re.fullmatch(r"[A-Za-z0-9_]{3,64}", bot_username):
        return f"https://t.me/{bot_username}"
    return ""


def _resolve_update_interval() -> int:
    try:
        interval = int(config.SUBSCRIPTION_PROFILE_UPDATE_INTERVAL)
    except (TypeError, ValueError):
        return 12
    return max(1, interval)


def build_subscription_headers(account) -> Dict[str, str]:
    """Build standard HTTP response headers for modern VPN subscription clients."""
    used = max(0, int(getattr(account, "used_traffic", 0) or 0))
    raw_limit = getattr(account, "data_limit", None)
    total = int(raw_limit) if raw_limit and int(raw_limit) > 0 else 0

    expired_at = getattr(account, "expired_at", None)
    expire_ts = int(_to_utc(expired_at).timestamp()) if expired_at else 0

    title = _sanitize_header_value(_resolve_profile_title(account)) or "VPN"
    title_b64 = base64.b64encode(title.encode("utf-8")).decode("ascii")
    title_quoted = urllib.parse.quote(title, safe="")
    ascii_fallback = re.sub(r"[^A-Za-z0-9._-]", "_", title).strip("_") or "subscription"

    update_interval = _resolve_update_interval()

    headers: Dict[str, str] = {
        "Subscription-Userinfo": (
            f"upload=0; download={used}; total={total}; expire={expire_ts}"
        ),
        "Profile-Title": f"base64:{title_b64}",
        "Content-Disposition": (
            f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{title_quoted}"
        ),
        "Profile-Update-Interval": str(update_interval),
    }

    support_url = _resolve_support_url()
    if support_url:
        headers["Support-Url"] = support_url
        headers["Profile-Web-Page-Url"] = support_url

    return headers


def _format_num(value: float) -> str:
    formatted = f"{value:.1f}"
    if formatted.endswith(".0"):
        return formatted[:-2]
    return formatted


def _bytes_to_compact_parts(num_bytes: int) -> Tuple[str, str]:
    """Return (number_str, unit_str) for compact mobile display."""
    safe_bytes = max(0, int(num_bytes or 0))
    if safe_bytes == 0:
        return ("0", "")
    if safe_bytes >= _BYTES_IN_GB:
        return (_format_num(safe_bytes / _BYTES_IN_GB), "G")
    mb_val = max(1, round(safe_bytes / _BYTES_IN_MB))
    return (str(mb_val), "M")


def format_traffic_compact(used_bytes: int, limit_bytes: Optional[int]) -> str:
    """Format used/total traffic ultra-compactly (e.g. '12.5/50G', '500M/50G', '12.5G/∞')."""
    used_num, used_unit = _bytes_to_compact_parts(used_bytes)

    if not limit_bytes or int(limit_bytes) <= 0:
        return f"{used_num}{used_unit}/∞"

    limit_num, limit_unit = _bytes_to_compact_parts(int(limit_bytes))
    if used_unit == limit_unit or used_num == "0":
        return f"{used_num}/{limit_num}{limit_unit}"
    return f"{used_num}{used_unit}/{limit_num}{limit_unit}"


def build_legacy_status_remark(account, now: Optional[datetime] = None) -> str:
    """Build a short Persian status remark suitable for narrow mobile screens."""
    now_utc = _to_utc(now) if now else datetime.now(timezone.utc)

    used = max(0, int(getattr(account, "used_traffic", 0) or 0))
    raw_limit = getattr(account, "data_limit", None)
    limit = int(raw_limit) if raw_limit and int(raw_limit) > 0 else 0
    traffic_str = format_traffic_compact(used, limit)

    enabled = bool(getattr(account, "enable", True))
    if not enabled:
        return f"⛔ غیرفعال{_LRM} | {traffic_str}"

    expired_at = getattr(account, "expired_at", None)
    if expired_at is not None:
        exp_utc = _to_utc(expired_at)
        if exp_utc <= now_utc:
            return f"⛔ منقضی{_LRM} | {traffic_str}"

    if limit > 0 and used >= limit:
        return f"⛔ اتمام حجم{_LRM} | {traffic_str}"

    if expired_at is None:
        return f"📊 {traffic_str} | ⏳ نامحدود"

    remaining_seconds = (_to_utc(expired_at) - now_utc).total_seconds()
    if remaining_seconds < 86400:
        days_str = "امروز"
    else:
        days_left = math.ceil(remaining_seconds / 86400)
        days_str = f"{days_left} روز"

    return f"📊 {traffic_str} | ⏳ {days_str}"


def build_legacy_status_link(account, now: Optional[datetime] = None) -> str:
    """Return a non-routable VLESS info config link for legacy clients."""
    remark = build_legacy_status_remark(account, now=now)
    encoded_remark = urllib.parse.quote(remark.encode("utf-8"))
    return (
        "vless://00000000-0000-0000-0000-000000000000@127.0.0.1:443"
        f"?encryption=none&security=none&type=tcp#{encoded_remark}"
    )


def wants_page(
    accept: Optional[str], user_agent: Optional[str], *, other_params: bool
) -> bool:
    """A person in a browser, not an app: everything else gets the config as before."""
    return (
        not other_params
        and "text/html" in (accept or "").lower()
        and "mozilla/" in (user_agent or "").lower()
        and not supports_subscription_headers(user_agent)
    )


def page_headers(nonce: str) -> Dict[str, str]:
    return {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex",
        "Vary": "Accept, User-Agent",
        "X-Content-Type-Options": "nosniff",
        # only the nonce'd style and script, and the QR as an inline image
        "Content-Security-Policy": (
            "default-src 'none'; img-src data:; "
            f"style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        ),
    }


def _qr_data_uri(link: str) -> str:
    picture = io.BytesIO()
    qrcode.make(link).save(picture)
    return "data:image/png;base64," + base64.b64encode(picture.getvalue()).decode()


_PAGE_CSS = """
:root{color-scheme:light dark;--bg:#f4f6f8;--card:#fff;--text:#1a1d21;--muted:#4a5560;
--line:#c9d1d9;--ok:#0b6b2e;--bad:#a4161a;--accent:#0b57d0;--accent-text:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#101316;--card:#1b2026;--text:#f1f3f5;
--muted:#b4bec8;--line:#3a444e;--ok:#6fdc8c;--bad:#ff8a8d;--accent:#8ab4ff;--accent-text:#0b1220}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.7 Tahoma,Vazirmatn,sans-serif}
main{max-width:30rem;margin:0 auto;padding:1rem}
section{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem;margin-bottom:1rem}
h1{font-size:1.25rem;margin:0 0 .5rem;overflow-wrap:anywhere}
dl{margin:0;display:grid;grid-template-columns:auto 1fr;gap:.25rem 1rem}
dt{color:var(--muted)}dd{margin:0;text-align:left;overflow-wrap:anywhere}
.state{font-weight:700}.on{color:var(--ok)}.off{color:var(--bad)}
progress{width:100%;height:.75rem;margin-top:.5rem}
.qr{text-align:center}.qr img{width:min(14rem,100%);height:auto;background:#fff;padding:.5rem;
border-radius:8px;image-rendering:pixelated}
label{display:block;color:var(--muted);margin-bottom:.25rem}
input{width:100%;padding:.6rem;border:1px solid var(--line);border-radius:8px;background:var(--bg);
color:var(--text);font:14px monospace;direction:ltr;text-align:left}
button,a.btn{display:block;width:100%;margin-top:.6rem;padding:.7rem;border:0;border-radius:8px;
background:var(--accent);color:var(--accent-text);font:inherit;font-weight:700;text-align:center;
text-decoration:none;cursor:pointer}
button:focus-visible,a.btn:focus-visible,input:focus-visible{outline:3px solid var(--text);outline-offset:2px}
"""

_PAGE_JS = """
var b=document.getElementById('copy'),i=document.getElementById('link'),s=document.getElementById('done');
b.addEventListener('click',function(){
function ok(){s.textContent='کپی شد.';}
function old(){i.select();try{document.execCommand('copy');ok();}catch(e){s.textContent='کپی نشد؛ لینک را نگه دارید و کپی کنید.';}}
if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(i.value).then(ok,old);}else{old();}
});
"""


def build_subscription_page(
    account, link: str, nonce: str, now: Optional[datetime] = None
) -> str:
    """The page for a person who opens the link in a browser. Everything shown is escaped."""
    now_utc = _to_utc(now) if now else datetime.now(timezone.utc)
    used = max(0, int(getattr(account, "used_traffic", 0) or 0))
    raw_limit = getattr(account, "data_limit", None)
    limit = int(raw_limit) if raw_limit and int(raw_limit) > 0 else 0
    expired_at = getattr(account, "expired_at", None)

    if not getattr(account, "enable", True):
        state, ok = "غیرفعال", False
    elif expired_at is not None and _to_utc(expired_at) <= now_utc:
        state, ok = "منقضی‌شده", False
    elif limit and used >= limit:
        state, ok = "حجم تمام شده", False
    else:
        state, ok = "فعال", True

    if expired_at is None:
        left = "نامحدود"
    elif _to_utc(expired_at) <= now_utc:
        left = "تمام شده"
    else:
        seconds = (_to_utc(expired_at) - now_utc).total_seconds()
        left = (
            "کمتر از یک روز" if seconds < 86400 else f"{math.ceil(seconds / 86400)} روز"
        )

    traffic = format_traffic_compact(used, limit)
    bar = (
        f'<progress max="{limit}" value="{min(used, limit)}" '
        'aria-label="حجم مصرف‌شده"></progress>'
        if limit
        else ""
    )
    name = html.escape(_resolve_profile_title(account))
    support = _resolve_support_url()
    support_html = (
        f'<a class="btn" href="{html.escape(support)}" rel="noopener noreferrer">پشتیبانی</a>'
        if support
        else ""
    )
    link_html = ""
    if link:
        link_html = (
            '<section class="qr"><img alt="کد QR لینک اشتراک" '
            f'src="{html.escape(_qr_data_uri(link))}"></section>'
            '<section><label for="link">لینک اشتراک</label>'
            f'<input id="link" readonly value="{html.escape(link)}">'
            '<button id="copy" type="button">کپی لینک</button>'
            '<p id="done" role="status" aria-live="polite"></p>'
            f"{support_html}</section>"
            f'<script nonce="{nonce}">{_PAGE_JS}</script>'
        )
    elif support_html:
        link_html = f"<section>{support_html}</section>"

    return (
        '<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex"><title>اشتراک من</title>'
        f'<style nonce="{nonce}">{_PAGE_CSS}</style></head><body><main>'
        f"<section><h1>{name}</h1><dl><dt>وضعیت</dt>"
        f'<dd class="state {"on" if ok else "off"}">{state}</dd>'
        f"<dt>زمان باقی‌مانده</dt><dd>{left}</dd>"
        f'<dt>مصرف</dt><dd dir="ltr">{html.escape(traffic)}</dd></dl>{bar}</section>'
        f"{link_html}</main></body></html>"
    )
