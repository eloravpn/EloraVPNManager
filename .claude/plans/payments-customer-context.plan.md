# Plan: Payments Page & Forms Usability Improvements — Milestone 2

**Source PRD**: `.claude/prds/payments-page-ux-improvements.prd.md`
**Selected Milestone**: Milestone 2 — Rich Customer & Order Context in Forms
**Complexity**: Small

## Summary
Upgrade the shared customer and order context components (`UserInfo` and `OrderInfo`) used inside the Payment and Order forms so admins immediately see active vs. total account counts, total valid order count, last purchase summary (date, service, net amount), current balance, and a scannable expandable previous-orders list with status chips and net totals. Extract pure customer-stats helpers for deterministic calculation and unit testing, and wire loading state cleanly so switching users never flashes stale stats.

## Patterns to Mirror
| Category | Source | Pattern |
|---|---|---|
| Frontend Shared Components | `../EloraVPNManagerPanel/src/pages/components/user_info/index.js:1-80` | MUI `Grid` / `Box` / `Typography` / `Skeleton` card receiving `{ user, isLoading }` |
| Frontend Order History Banner | `../EloraVPNManagerPanel/src/pages/components/user_info/OrderInfo.js:1-84` | Expandable MUI summary card receiving `{ orders, user, balance }` used by both Payment and Order forms |
| Frontend Pure Utilities & Tests | `../EloraVPNManagerPanel/src/pages/payments/add_edit/discountUtils.js` & `.test.js` | Pure JS helpers decoupled from React state with Jest unit tests |
| Date & Currency Formatting | `../EloraVPNManagerPanel/src/pages/components/user_info/OrderInfo.js:14` | `getDayPersian` and `separateNum` from `utils` |

## Files to Change
| File | Action | Why |
|---|---|---|
| `../EloraVPNManagerPanel/src/pages/components/user_info/customerStats.js` | CREATE | Pure helpers: `isAccountActive(account, now)`, `summarizeCustomerContext({ user, orders, balance, now })` returning active/total account counts, valid order count, total spent (net of discounts, excluding canceled), and last purchase details |
| `../EloraVPNManagerPanel/src/pages/components/user_info/customerStats.test.js` | CREATE | Unit tests covering active/expired/disabled/depleted accounts, last purchase detection, canceled-order exclusion, and null-safe defaults |
| `../EloraVPNManagerPanel/src/pages/components/user_info/OrderInfo.js` | UPDATE | Redesign into a compact, scannable Customer & Purchase Summary card with 4 KPI tiles (**Active Accounts**, **Total Orders**, **Last Purchase**, **Balance**), loading skeleton, and an enhanced expandable **Previous Orders** list showing service/custom title, status chip, net amount (with discount indicator), and Persian date |
| `../EloraVPNManagerPanel/src/pages/components/user_info/index.js` | UPDATE | Display active vs. total accounts badge (`Active: X / Total: Y`) using `isAccountActive`, and fix external Telegram link (`rel="noreferrer"`) |
| `../EloraVPNManagerPanel/src/pages/payments/add_edit/AddEdit.js` | UPDATE | Pass `isLoading={isLoadingOrders}` to `OrderInfo` so switching users shows a clean loading state instead of stale metrics |

## Tasks

### Task 1: Pure customer context & active-account helpers + unit tests
- **Action**:
  1. Create `../EloraVPNManagerPanel/src/pages/components/user_info/customerStats.js` exporting:
     - `isAccountActive(account, now = new Date())`: returns `true` when `account.enable` is truthy, not expired (`!account.expired_at || new Date(account.expired_at) > now`), and not traffic-depleted (`!account.data_limit || account.data_limit <= 0 || (account.used_traffic || 0) < account.data_limit`).
     - `summarizeCustomerContext({ user, orders = [], balance = 0, now = new Date() })`: computes:
       - `totalAccounts`, `activeAccounts`
       - `totalOrders` (count of all orders), `validOrdersCount` (non-canceled)
       - `totalSpent` (sum of `max(0, total - (total_discount_amount || 0))` across non-canceled orders)
       - `lastPurchase`: most recent non-canceled order (by `modified_at || created_at`), with `{ id, serviceName, netAmount, date, status }`, or `null` if none
       - `currentBalance`: null-safe `user?.balance ?? balance ?? 0`
  2. Create `../EloraVPNManagerPanel/src/pages/components/user_info/customerStats.test.js` testing all active/inactive account edge cases, last-purchase ordering, net spent calculation, and empty/null inputs.
- **Mirror**: `../EloraVPNManagerPanel/src/pages/payments/add_edit/discountUtils.js` and `discountUtils.test.js`.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel test --watchAll=false src/pages/components/user_info/customerStats.test.js`

### Task 2: Redesign `OrderInfo.js` as a compact Customer & Order History Summary card
- **Action**: Update `../EloraVPNManagerPanel/src/pages/components/user_info/OrderInfo.js`:
  - Accept `{ orders = [], user = null, balance = 0, isLoading = false }` (preserving full backwards compatibility with `pages/orders/add_edit/AddEdit.js`).
  - Render a compact outlined `Paper` card with 4 scannable summary metrics in a responsive `Grid`:
    1. **Active Accounts**: `{activeAccounts} / {totalAccounts}`
    2. **Orders**: `{totalOrders}` (plus total net spent subtitle)
    3. **Last Purchase**: date (`getDayPersian`) + service name & net amount (or `No purchases yet`)
    4. **Balance**: `{separateNum(currentBalance)}`
  - Include an expandable **Previous Orders ({totalOrders})** toggle button (with `ExpandMore` / `ExpandLess`) showing a scrollable list of prior orders with service name, status `Chip` (color-coded by status), net amount, discount note (if any), and Persian date, plus a clean empty state when no orders exist.
  - Show `Skeleton` placeholders when `isLoading` is true.
- **Mirror**: MUI `Paper` / `Grid` / `Chip` / `List` / `Skeleton` patterns in `EloraVPNManagerPanel`.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel build`

### Task 3: Enhance `UserInfo` active-account count & wire loading state in `payments/add_edit/AddEdit.js`
- **Action**:
  1. Update `../EloraVPNManagerPanel/src/pages/components/user_info/index.js` to show `Active Accounts: X / Y` using `isAccountActive` and add `rel="noreferrer"` on the Telegram link.
  2. Update `../EloraVPNManagerPanel/src/pages/payments/add_edit/AddEdit.js` to pass `isLoading={isLoadingOrders}` to `<OrderInfo />`.
- **Mirror**: `../EloraVPNManagerPanel/src/pages/components/user_info/index.js`.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel lint` and `yarn --cwd ..\EloraVPNManagerPanel build`

## Validation
```powershell
# Frontend unit tests and production build (run in a Node-enabled shell)
yarn --cwd ..\EloraVPNManagerPanel test --watchAll=false
yarn --cwd ..\EloraVPNManagerPanel build
```

## Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| `OrderInfo` is shared with `pages/orders/add_edit/AddEdit.js` which passes `{ orders, user, balance }` without `isLoading` | Low | Default `isLoading = false`, `orders = []`, `user = null`, `balance = 0` so existing callers work without changes. |
| `orders` returned by `/orders/` may be unsorted if a caller omits `sort=-modified` | Low | Sort defensively inside `summarizeCustomerContext` when finding `lastPurchase` so the most recent purchase is always accurate. |

## Acceptance
- [ ] All tasks complete
- [ ] Active accounts, total orders, last purchase, balance, and expandable previous orders are clearly displayed when a user is selected
- [ ] Backwards compatible with `pages/orders/add_edit/AddEdit.js`
- [ ] Unit tests cover `isAccountActive` and `summarizeCustomerContext`
