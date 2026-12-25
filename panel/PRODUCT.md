# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **VPN Service Admins / Owners:** Configure and monitor multi-zone infrastructure (`Zones`, `Hosts`), X-UI synchronization (`Inbounds`, `Inbound Configs`), subscription plans (`Services`), payment accounts, SSL, and Telegram bot settings across both desktop and mobile browsers.
- **Support & Sales Operators:** Handle day-to-day customer management (`Users`), VPN subscription provisioning and troubleshooting (`Accounts`, data limits, durations, bandwidth usage logs), `Orders`, `Payments` (verifying transfers, discounts, and balances), `Transactions`, and single or bulk customer `Notifications` across desktop and mobile browsers.

## Product Purpose

Elora Panel is the web operations, support, and commerce control panel for Elora VPN Manager. It centralizes multi-zone server and X-UI inbound management, customer VPN account lifecycle and traffic monitoring, Telegram notifications, and order/payment reconciliation into one interface. Success means admins and support/sales operators can resolve customer requests, verify payments, provision or extend subscriptions, and monitor zone health quickly without manual server-by-server intervention or billing errors.

## Positioning

Unifies distributed multi-zone X-UI node synchronization, subscription URL delivery, Telegram bot customer communication, and built-in order/payment/wallet tracking in a single self-hosted operations panel—eliminating the split between VPN node administration and customer sales/support tooling.

## Operating Context

Used continuously throughout the day on both desktop workstations (`GridDesktop`) and mobile browsers (`GridMobileV2` / `GridMobileV3`), often alongside Telegram customer support conversations and local banking/transfer checks. Operators inspect consolidated customer context (`OrderInfo` / `customerStats`: active vs. total accounts, order history, wallet balance, total spend), verify incoming payments against configured `PaymentAccounts`, and monitor hourly and daily zone traffic charts in `Asia/Tehran` time.

## Capabilities and Constraints

- **Application Architecture:** React 18 single-page application (`react-scripts`, React Router v6, Redux + Thunk, Formik + Yup, MUI v5, `@mui/x-data-grid`, `@mui/x-date-pickers`, ApexCharts) served from `/static/` and communicating with the `EloraVPNManager` REST API (`window.appConfig.BASE_URL` / `REACT_APP_BASE_URL`).
- **Language & Regional Conventions:** Keep an **English LTR** interface while preserving **Iran/Tehran operational conventions**, including reports, charts and day filters in `Asia/Tehran` days for everyone, Jalali/Persian date helpers (`moment-jalaali`, `getDayPersian`), grouped numeric formatting (`separateNum`), and local manual/payment-account commerce workflows.
- **Core Domain Terminology:** Preserve established domain terms across routes and forms: `Users`, `Accounts`, `Zones`, `Hosts`, `Inbounds`, `Inbound Configs`, `Services`, `Orders`, `Payments`, `Transactions`, `Payment Accounts`, and `Notifications`.
- **Roles:** There are two. **Owners** can do everything. **Admins** do the daily work and cannot open Admins, Settings, Zones, Hosts, Inbounds and Inbound Configs, or change payment accounts and bonus rules. The server enforces this; the panel hides the pages (`owner: true` in `MenuConfig`, `OwnerRoute`). Finer roles are not planned until explicitly scoped.
- **Personal Preferences:** Each admin chooses their time zone, Gregorian or Jalali dates, help language, first page, rows per table and bot alerts in My profile. Single moments (created, paid, expires) follow the admin's zone, with a zone label outside Tehran. Days stay Tehran days, so that everyone sees the same totals.

## Brand Commitments

- **Product Identity:** **Elora** / **Elora Panel** (`public/config.json`, `public/manifest.json`), using the `elora` local-storage prefix.

## Evidence on Hand

- Production React codebase spanning `src/pages/` (`dashboard`, `users`, `accounts`, `notifications`, `zones`, `hosts`, `inbounds`, `inbounds_configs`, `orders`, `services`, `payments`, `transactions`, `settings`) and brand icon assets (`public/favicon.ico`, `public/logo96.png`, `public/logo192.png`, `public/logo512.png`).
- No external customer testimonials, SLA guarantees, or public marketing claims are present in the repository; future surfaces must not fabricate them.

## Product Principles

1. **Unified customer context first:** Keep account status, bandwidth consumption, wallet balance, and order/payment history visible together where support and sales operators make decisions.
2. **Error-resistant billing and provisioning:** Make net amounts, discounts, data limits, durations, and target zones/inbounds explicit before an operator commits a change.
3. **Desktop and mobile operational parity:** Treat mobile browser layouts and desktop data grids as equally critical operational surfaces rather than desktop-only views with degraded fallbacks.
4. **Clean English LTR with local operational accuracy:** Maintain clear English LTR labels and navigation while preserving Tehran days in reports, Jalali dates by default, and local payment-reconciliation workflows.
