# In-App Subscription Traffic Usage & End-of-Service Display

## Problem
Paying and test VPN customers cannot see their remaining traffic usage or end-of-service date inside their VPN client apps (such as V2Box, Happ, v2rayNG, Streisand, and legacy clients). Checking account status through the Telegram bot is inconvenient and often missed because many customers mute the bot. Because competing VPN sellers already display usage and expiration directly inside client apps, this gap is causing customer churn and unnecessary support requests.

## Evidence
- Churned customers explicitly cited the lack of in-app traffic and expiration visibility as a reason for leaving for competing sellers.
- Active customers regularly contact support requesting in-app display of remaining traffic and end-of-service dates.

## Users
- **Primary**: All paying and test VPN customers who import their subscription link into modern or legacy VPN client apps on mobile and desktop devices.
- **Not for**: Panel administrators looking for back-office analytics or billing dashboards, and customers who only use standalone single-node configs outside a subscription link.

## Hypothesis
We believe **delivering standard subscription metadata to modern VPN apps and a compact Persian top-of-list status config to legacy apps** will **eliminate the friction of checking the Telegram bot and close the competitive feature gap** for **all paying and test VPN customers**.
We'll know we're right when **support inquiries asking for traffic/expiry drop and customer churn attributed to missing in-app status decreases**.

## Success Metrics
| Metric | Target | How measured |
|---|---|---|
| Support inquiries about remaining traffic or expiry | TBD — needs validation via baseline support ticket count over 2 weeks pre/post launch | Support message tagging / ticket count |
| Customer churn mentioning missing in-app status | TBD — needs validation via exit feedback / renewal tracking over 1 billing cycle | Churn feedback & renewal rate comparison |
| Client compatibility across target apps | 100% of major target apps (V2Box, Happ, modern v2rayNG, Streisand) render native usage/expiry; legacy clients render compact top status config without truncation | Manual QA checklist across target iOS/Android/Desktop clients |

## Scope
**MVP** — Provide every customer with accurate traffic usage and end-of-service visibility inside their VPN client app:
1. **Modern Client Standard Support**: Return standard subscription metadata (`Subscription-Userinfo` for used traffic, total limit, and expiration date) along with essential companion metadata (`Profile-Title`, `Profile-Update-Interval`, and optional `Support-Url` / `Profile-Web-Page-Url`) so V2Box, Happ, modern v2rayNG, Streisand, and other compliant clients display native usage bars, expiry dates, profile names, and automatic refreshes.
2. **Legacy Client Fallback (Top-of-List Status Config)**: For clients that do **not** support standard subscription metadata, prepend a single non-routable status config at the very top of the config list. This config must:
   - Be shown **only** to legacy/non-supporting clients (never duplicated on modern clients that already display the native status bar).
   - Use **Persian** text kept **ultra-compact** for narrow mobile screen widths so key numbers are never truncated.
   - Display **used traffic vs. total traffic**, **remaining days**, and the **Jalali (Shamsi) end-of-service date** (e.g., `📊 12.5/50GB | ⏳ 14روز (05/12)` — exact string length validated on narrow screens).
3. **Special Account State Handling**:
   - **Unlimited traffic**: Display as unlimited (`∞` / `نامحدود`) in legacy fallback and as unmetered in standard metadata.
   - **No expiration date**: Display as unlimited duration (`∞` / `نامحدود`) in legacy fallback and omit/zero expiry in standard metadata.
   - **Expired / Traffic depleted / Disabled**: Still surface a clear, compact Persian status message at the top for legacy clients (e.g., `⛔ منقضی شده`, `⛔ اتمام حجم`, `⛔ غیرفعال`) alongside accurate status metadata for modern clients so the customer immediately knows why the service stopped.

**Out of scope**
- Admin UI for customizing status templates or per-user text — adds UI complexity not needed to validate the core retention impact.
- In-app broadcast announcements (`Announce` banner management) — separate marketing/operations capability beyond usage and expiry visibility.
- Non-V2Ray subscription formats (e.g., Clash YAML, Sing-box JSON) — separate client ecosystem effort.
- Separate upload vs. download breakdown — total used traffic against total quota satisfies customer needs.
- Showing the top status config on modern clients — explicitly excluded to keep the node list clean where native UI already exists.

## Delivery Milestones
<!-- Business outcomes, not engineering tasks. /plan turns each into a plan. -->
<!-- Status: pending | in-progress | complete -->

| # | Milestone | Outcome | Status | Plan |
|---|---|---|---|---|
| 1 | Standard subscription metadata for modern clients | Customers on V2Box, Happ, Streisand, and modern v2rayNG see native traffic usage, total quota, expiration date, profile title, and auto-refresh on subscription update. | complete | `.claude/plans/subscription-usage-expiry-display.plan.md` |
| 2 | Compact Persian top-of-list status config for legacy clients | Customers on legacy/non-supporting clients see a concise Persian status entry at the top of their config list with used/total traffic, remaining days, Jalali expiry date, and clear special-state labels, while modern clients remain clutter-free. | complete | `.claude/plans/subscription-usage-expiry-display.plan.md` |

## Open Questions
- [ ] **Unknown client default**: If a client does not identify itself clearly as modern or legacy, should it default to receiving the legacy top-of-list status config (safer visibility) or headers only (cleaner node list)?
- [ ] **v2rayNG version boundary**: Older v2rayNG versions ignore `Subscription-Userinfo`, while recent versions support it — what version threshold or fallback rule should govern whether v2rayNG receives the top status config?
- [ ] **Support/Web URL target**: Should `Support-Url` / `Profile-Web-Page-Url` link to the Telegram bot, a support handle, or remain optional when not configured?
- [ ] **Narrow mobile screen budget**: On 360px-wide mobile screens, does a single compact line (e.g., `📊 12.5/50G | 14روز 05/12`) fit reliably across legacy apps, or should traffic and expiry be validated on actual devices before locking the final wording?

## Risks
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Misidentifying a modern client as legacy (or vice versa) causes duplicate status or missing status | Medium | Medium | Maintain an explicit, verified compatibility matrix for V2Box, Happ, Streisand, v2rayNG, Hiddify, and test against real client apps before release. |
| Long Persian status text gets truncated on narrow mobile screens, hiding the expiry date or traffic | Medium | High | Enforce a strict character budget, abbreviate units/dates (e.g., `12.5/50G`, `14روز`, `05/12`), and test on narrow mobile viewports. |
| Customer taps the dummy top status config expecting it to connect | Low | Medium | Clearly distinguish it visually with status emojis/labels and ensure it fails cleanly without hanging the client. |
| Cached subscriptions in client apps show stale usage/expiry | Medium | Medium | Set a sensible `Profile-Update-Interval` so modern apps refresh automatically, and document refresh behavior for support. |

---
*Status: DRAFT — requirements only. Implementation planning pending via /plan.*
