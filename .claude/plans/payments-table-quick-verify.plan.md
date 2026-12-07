# Plan: Payments Page & Forms Usability Improvements — Milestone 3

**Source PRD**: `.claude/prds/payments-page-ux-improvements.prd.md`
**Selected Milestone**: Milestone 3 — Streamlined Payments Table & Quick Verification
**Complexity**: Medium

## Summary
Upgrade the `/payments` table and backend listing/verification APIs so admins can see each payment's linked Payment Account and Order directly in the table, filter by verification status (`verify`), payment account (`payment_account_id`), and date range (`start_date` / `end_date`) with reliable reset, and toggle verification in 1 click without opening the full Edit modal (even on `PAID` payments).

## Patterns to Mirror
| Category | Source | Pattern |
|---|---|---|
| Backend Schemas | `src/commerce/schemas.py:179-191,232-239` | Pydantic `PaymentResponse` with nested optional ORM response models (`orm_mode = True`) |
| Backend Filtering & Date Ranges | `src/commerce/service.py:447-496,668-701` | `get_orders` / `get_payments` optional query filters (`start_date`, `end_date`, `status`, `user_id`) + `_get_query_result` |
| Backend Router & Errors | `src/commerce/router.py:316-405` | FastAPI route with `Admin.get_current`, `404` on missing record, `409` on domain/DB error |
| Backend Tests | `tests/test_payment_with_order.py` | Built-in Python `unittest` suite run via `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` |
| Frontend Grid & Filters | `../EloraVPNManagerPanel/src/pages/payments/index.js:77-203` & `columns.js:1-46` | `CustomGrid` with `columns`, `rowActions` / `moreActions`, `gridRef.current.editRow(data)`, and Formik `CustomDrawer` filter panel |

## Files to Change
| File | Action | Why |
|---|---|---|
| `src/commerce/schemas.py` | UPDATE | Add `payment_account: Optional[PaymentAccountResponse]` to `PaymentResponse`, and add `PaymentVerifyUpdate` schema (`verify: bool`) |
| `src/commerce/service.py` | UPDATE | Extend `get_payments` with optional `verify`, `payment_account_id`, `start_date`, `end_date` filters; add `set_payment_verify(db, db_payment, verify)` that updates `verify` cleanly without altering ledger/status |
| `src/commerce/router.py` | UPDATE | Expose `verify`, `payment_account_id`, `start_date`, `end_date` query params on `GET /payments/`; add `PATCH /payments/{payment_id}/verify` endpoint |
| `tests/test_payments_table_verify.py` | CREATE | Unit tests for `set_payment_verify` (including `PAID` payments), `get_payments` filter query composition (`verify`, `payment_account_id`, `start_date`, `end_date`), and `PaymentResponse` including `payment_account` |
| `../EloraVPNManagerPanel/src/pages/payments/columns.js` | UPDATE | Widen `User` column (`160`), add `Payment Account` (`payment_account.card_number` / bank) and `Order` (`order.service.name` / `#id`) columns |
| `../EloraVPNManagerPanel/src/pages/payments/index.js` | UPDATE | Add 1-click `Toggle Verify` action (`PATCH /payments/{id}/verify`) updating the row in-place via `gridRef.current.editRow`; expand filter drawer with Verification Status, Payment Account, and Date Range (`start_date`, `end_date`), and make Reset clear and immediately re-query the grid |

## Tasks

### Task 1: Backend `PaymentResponse`, `get_payments` filters, and `PATCH /payments/{id}/verify`
- **Action**:
  1. In `src/commerce/schemas.py`:
     - Add `payment_account: Optional[PaymentAccountResponse] = None` to `PaymentResponse` (and ensure `PaymentResponse.update_forward_refs()` resolves it).
     - Add `PaymentVerifyUpdate(BaseModel)` with `verify: bool`.
  2. In `src/commerce/service.py`:
     - Extend `get_payments` with optional `verify: Optional[bool] = None`, `payment_account_id: int = 0`, `start_date: Optional[datetime.datetime] = None`, `end_date: Optional[datetime.datetime] = None` (filtering `Payment.paid_at >= start_date` and `Payment.paid_at <= end_date`).
     - Add `set_payment_verify(db: Session, db_payment: Payment, verify: bool) -> Payment` that updates `db_payment.verify = verify`, commits, refreshes, and returns `db_payment` without triggering `PaymentPaidStatusError` or duplicate ledger transactions.
  3. In `src/commerce/router.py`:
     - Add `verify: Optional[bool] = None`, `payment_account_id: int = 0`, `start_date: Optional[datetime] = None`, `end_date: Optional[datetime] = None` to `GET /payments/`.
     - Add `@payment_router.patch("/payments/{payment_id}/verify", tags=["Payment"], response_model=PaymentResponse)` calling `commerce_service.set_payment_verify`.
- **Mirror**: `src/commerce/service.py:447-496` (`get_orders` date filters) and `src/commerce/router.py:316-405`.
- **Validate**: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`

### Task 2: Backend unit tests (`tests/test_payments_table_verify.py`)
- **Action**: Write `unittest` tests covering:
  - `set_payment_verify` toggling `verify` on both `PENDING` and `PAID` payments without raising `PaymentPaidStatusError` or creating transactions.
  - `get_payments` applying `verify=False`, `verify=True`, `payment_account_id`, `start_date`, and `end_date` filters cleanly (and skipping them when `None`/`0`).
  - `PaymentVerifyUpdate` schema validation.
- **Mirror**: `tests/test_payment_with_order.py`.
- **Validate**: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`

### Task 3: Upgrade `/payments` table columns (`columns.js`)
- **Action**: Update `../EloraVPNManagerPanel/src/pages/payments/columns.js`:
  - Widen `User` (`user.full_name`) from `100` to `160`.
  - Add `Payment Account` column (`payment_account.card_number`, width `150`, `renderCell: 'complexField'`) and `Bank` (`payment_account.bank_name`, width `110`, `renderCell: 'complexField'`).
  - Add `Order` column (`order.service.name`, width `130`, `renderCell: 'complexField'`).
  - Keep existing `Total`, `Method`, `Status`, `Verify`, `Paid`, and `Modified` columns cleanly ordered.
- **Mirror**: `../EloraVPNManagerPanel/src/pages/payments/columns.js:1-46`.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel build`

### Task 4: 1-click quick verify & expanded filter drawer on `/payments` (`index.js`)
- **Action**: Update `../EloraVPNManagerPanel/src/pages/payments/index.js`:
  - Add `handleToggleVerify({ row })` calling `HttpService().patch(`${api.payments}/${row.id}/verify`, { verify: !row.verify })`, showing toast via `Http.success`, and updating the row immediately with `gridRef.current.editRow(res.data)`.
  - Wire `Toggle Verify` into `moreActions` (with `check_circle` / `verified` icon) so admins can verify/unverify in 1 click without opening the Edit modal.
  - Load `paymentAccounts` via `usePaymentAccounts()` and expand the filter drawer with:
    - `method` (`Select`)
    - `verify` (`Select`: All / Verified / Unverified)
    - `payment_account_id` (`Autocomplete` formatted with `formatPaymentAccountLabel`)
    - `user_id` (`UserSelect`)
    - `start_date` and `end_date` (`DatePicker`)
  - Fix the **Reset** button so clicking it resets Formik values AND immediately calls `gridRef.current.filters(...)` and closes the drawer.
- **Mirror**: `../EloraVPNManagerPanel/src/pages/payments/index.js:77-203`.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel lint` and `yarn --cwd ..\EloraVPNManagerPanel build`

## Validation
```powershell
# Backend tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Frontend lint and build (run in a Node-enabled shell)
yarn --cwd ..\EloraVPNManagerPanel test --watchAll=false
yarn --cwd ..\EloraVPNManagerPanel build
```

## Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| `PaymentResponse` forward reference to `PaymentAccountResponse` if defined later in `schemas.py` | Low | `PaymentAccountResponse` is already in `src/commerce/schemas.py` and `PaymentResponse.update_forward_refs()` is called at module bottom. |
| `DatePicker` emits epoch ms or ISO string when sent as query param to FastAPI `datetime` | Medium | Normalize `start_date`/`end_date` to ISO-8601 strings (`new Date(val).toISOString()`) before passing to `gridRef.current.filters(...)`, which FastAPI parses natively. |
| `verify` filter `null` vs `false` in Formik/query params | Low | Omit `null`/`''` filter keys before passing to `gridRef.current.filters`, while preserving boolean `false` explicitly. |

## Acceptance
- [ ] All tasks complete
- [ ] Backend tests pass (`unittest`)
- [ ] Admins can verify/unverify any payment (including `PAID`) in 1 click from `/payments`
- [ ] Payment Account and linked Order are visible in `/payments` table
- [ ] Filters support Method, Verification Status, Payment Account, User, and Date Range with working Reset
