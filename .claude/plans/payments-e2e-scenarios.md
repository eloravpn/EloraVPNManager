# E2E Test Scenarios — `/payments` Page & Forms (Post-Critique Verification)

**Target URLs**:
- Frontend Panel: `http://localhost:3000` (Payments page: `http://localhost:3000/payments`)
- Backend API: `http://localhost:8000/api/`
- Admin Credentials: `admin` / `admin`

## Scenarios

### S1. Login & Navigation to `/payments`
- Log in at `http://localhost:3000` with `admin` / `admin` and navigate to `/payments`.
- **Expected**: Clean render, zero console errors, only ONE primary creation button (`New Payment / Order`).

### S2. Payments Table Columns & Readability
- Inspect table columns and rows.
- **Expected**: Columns include `User`, `Total`, `Order`, `Bank`, `Card`, `Method`, `Status`, `Verify`, `Paid`, `Modified`.

### S3. 1-Click Quick Verify (`Toggle Verify`)
- Open row actions menu on a payment row and click `Toggle Verify`.
- **Expected**: Toast displays `"Successful"` (typo fixed), `Verify` updates in-place without opening Edit modal. Toggle again to restore.

### S4. Expanded Filter Drawer, Unverified Display Fix, Active Filter Chips & Reset
- Open filter drawer, select `Verification = Unverified`.
- **Expected**: Combobox clearly displays `"Unverified"` (NOT blank!).
- Click `Search`.
- **Expected**: Active filter chip (`Verification: Unverified`) + `Clear filters` chip appear next to `New Payment / Order`, and grid filters accordingly.
- Click `Clear filters` chip (or reopen drawer and click `Reset`) and confirm chips disappear and full rows reload.

### S5. Unified Modal — Compact Customer Context (No Duplication)
- Click `New Payment / Order` and select a user.
- **Expected**:
  - `UserInfo` card does NOT duplicate `Active Accounts` (compact).
  - `OrderInfo` card shows 4 KPI tiles (**Active Accounts**, **Orders + Total**, **Last Purchase**, **Balance**).
  - Clicking `View History` expands **Previous Orders** cleanly.

### S6. Combined Payment + Order with Fixed & Percentage Discounts + Helper Copy
- In `Payment + Order` mode with a user selected:
  - Select a Service (or enter Base Order Price `100000`).
  - Verify helper text on `Order Fixed Discount` (`Deducted before % discount`) and `Payment Discount (%)` (`0–100%, applied after fixed discount`).
  - Enter Fixed Discount `10000` and Payment Discount `10%`.
  - Select a Payment Account (formatted `Bank - Owner (Card)`).
  - Verify live `Final Payable` summary math is exact, submit, verify `"Successful"` toast, modal closes, and new row appears in table.

### S7. Mode Switch Reset & Standalone Payment with Percentage Discount
- Click `New Payment / Order`, select a Service (populates `total`), then toggle to `Standalone Payment`.
- **Expected**: Previous service's `total` is cleanly reset to `0` (no state leakage across modes!).
- Select a user, enter Amount `100000`, Payment Discount `20%`, verify `Final Payable: 80,000`, submit, and verify new `80,000` row in table.

### S8. Form Validation, User Switching & Modal State Reset
- Open `New Payment / Order`, click Submit without selecting a user → validation blocks submission cleanly.
- Select User A, switch to User B → context updates without closing modal.
- Cancel, reopen `New Payment / Order` → confirm no stale `UserInfo` or `Service` from the previous open remains.
