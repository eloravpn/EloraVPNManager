# Plan: Payments Page & Forms Usability Improvements — Milestone 1

**Source PRD**: `.claude/prds/payments-page-ux-improvements.prd.md`
**Selected Milestone**: Milestone 1 — Unified Payment & Order Entry with Discounts
**Complexity**: Medium

## Summary
Replace the three overlapping creation buttons (`Create`, `Order`, `Order-V2`) on `/payments` with a single, clear **Payment & Order** modal (supporting both combined payment+order and standalone payment modes) backed by a new atomic backend endpoint `POST /payments/with-order`. Add transparent discount calculation supporting fixed numeric discounts on orders and percentage discounts on payments, fix null `payment_account_id` handling in payment creation, and upgrade form pickers (Payment Account with holder/bank + card number, Order with service/amount/status), validation, and field labels.

## Patterns to Mirror
| Category | Source | Pattern |
|---|---|---|
| Backend Naming & Schemas | `src/commerce/schemas.py:63-80,124-146` | Pydantic v1 `BaseModel` schemas (`PaymentCreate`, `OrderCreate`, `PaymentResponse`) with `Enum` status/method fields |
| Backend Error Handling | `src/commerce/router.py:52-91,274-313` | Router validates foreign keys (`404`), catches `IntegrityError` / `EloraApplicationError` and raises `HTTPException(status_code=409, detail=...)` |
| Backend Logging | `src/commerce/router.py:46,192` | `from src.logger import logger` and `logger.error(error)` on unexpected DB/domain errors |
| Backend Data Access | `src/commerce/service.py:355-396,600-632` | Service functions take `db: Session`, build ORM models, validate domain rules (`_validate_order`), persist, and trigger ledger transactions (`create_transaction`) |
| Backend Tests | `tests/test_subscription.py:1-40` | Built-in Python `unittest` suite run via `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` |
| Frontend Forms & Modals | `../EloraVPNManagerPanel/src/pages/payments/add_edit/index.js:1-18` & `AddEdit.js:23-98` | `Modal` wrapper with `refrence`, `Formik` + `yup` validation, MUI `Grid`, `HttpService().post/put`, and `Http.success` / `Http.error` toast helpers |
| Frontend API Constants | `../EloraVPNManagerPanel/src/components/httpService/api.js:1-26` | Central `api` object mapping resource keys to endpoint paths |

## Files to Change
| File | Action | Why |
|---|---|---|
| `src/commerce/schemas.py` | UPDATE | Add `PaymentWithOrderCreate` and `PaymentWithOrderResponse` schemas (with `payment_discount_percent` 0–100 and order fixed `extra_discount` >= 0) |
| `src/commerce/service.py` | UPDATE | Add atomic `create_payment_with_order` + pure discount calculation helper `calculate_payment_order_totals`; guard `db_payment_account` being `None` in `create_payment` |
| `src/commerce/router.py` | UPDATE | Add `POST /payments/with-order` endpoint delegating to `commerce_service.create_payment_with_order` |
| `tests/test_payment_with_order.py` | CREATE | Unit tests for discount calculations (fixed, percentage, combined stacking, clamping), atomic rollback on order validation failure, and null payment account handling |
| `../EloraVPNManagerPanel/src/components/httpService/api.js` | UPDATE | Register `paymentWithOrder: 'payments/with-order'` endpoint |
| `../EloraVPNManagerPanel/src/pages/payments/add_edit/AddEdit.js` | UPDATE | Upgrade into unified Payment / Payment + Order form with mode toggle, percentage payment discount, fixed numeric order discount, live breakdown summary, descriptive Payment Account & Order pickers, user switching, proper Yup validation, and clean labels |
| `../EloraVPNManagerPanel/src/pages/payments/add_edit/index.js` | UPDATE | Adjust modal width (`md`) and clear title (`Create Payment` / `Edit Payment`) |
| `../EloraVPNManagerPanel/src/pages/payments/index.js` | UPDATE | Consolidate `Create` / `Order` / `Order-V2` buttons into a clear primary `New Payment / Order` button (removing broken `Order-V2` wiring and unrefreshed `Order` wiring) |
| `../EloraVPNManagerPanel/src/pages/payments/add_edit/discountUtils.js` | CREATE | Pure JS helper mirroring backend discount math (`calculateDiscounts`) for live UI breakdown + Jest unit testability |
| `../EloraVPNManagerPanel/src/pages/payments/add_edit/discountUtils.test.js` | CREATE | Unit tests verifying live breakdown math (fixed discount, percentage discount, stacking, bounds) |

## Tasks

### Task 1: Backend schemas & pure discount calculation helper
- **Action**:
  1. In `src/commerce/schemas.py`, add `PaymentWithOrderCreate` containing payment fields (`user_id`, `payment_account_id`, `paid_at`, `verify`, `method`, `status`, `discount_percent: float = 0`) and order fields (`account_id`, `service_id`, `duration`, `data_limit`, `ip_limit`, `total`, `total_discount_amount`, `extra_discount: int = 0`, `order_status: OrderStatus = OrderStatus.paid`, `is_debt: bool = False`), plus `PaymentWithOrderResponse` returning both `payment: PaymentResponse` and `order: OrderResponse`.
  2. In `src/commerce/service.py`, add a pure helper `calculate_payment_order_totals(gross_total, service_discount, extra_discount, payment_discount_percent)` that:
     - Clamps `extra_discount >= 0` and `0 <= payment_discount_percent <= 100`.
     - Computes `after_fixed = max(0, gross_total - service_discount - extra_discount)`.
     - Computes `percent_discount_amount = round(after_fixed * payment_discount_percent / 100)`.
     - Returns `final_payable = max(0, after_fixed - percent_discount_amount)` and `total_discount_amount = service_discount + extra_discount + percent_discount_amount`.
- **Mirror**: `src/commerce/schemas.py:63-80` and `src/subscription/service.py` (pure helper functions).
- **Validate**: `.\.venv\Scripts\python.exe -m unittest tests.test_payment_with_order -v`

### Task 2: Atomic backend `create_payment_with_order` service & router endpoint
- **Action**:
  1. In `src/commerce/service.py`:
     - Fix `create_payment` line 610 to safely handle `db_payment_account is None` (`payment_account_id=None if db_payment_account is None else db_payment_account.id`).
     - Implement `create_payment_with_order(db, db_user, payload, db_payment_account, db_account, db_service)` using a single transaction boundary (`db.flush()` instead of premature intermediate `db.commit()`, rolling back everything on any validation or DB error):
       - Resolve gross total & service discount from `db_service` (if provided) or payload.
       - Compute final payable & total discount via `calculate_payment_order_totals`.
       - Create `Order` (with `total_discount_amount` including fixed + percentage discount) and `Payment` (with `order_id=db_order.id`, `total=final_payable`), validate order rules (`_validate_order` accounting for incoming payment credit if `payment.status == PaymentStatus.paid`), post both ledger transactions, and commit once.
  2. In `src/commerce/router.py`, add `@payment_router.post("/payments/with-order", tags=["Payment"], response_model=PaymentWithOrderResponse)` validating user, payment account, account, and service (`404` if missing), and mapping `EloraApplicationError` / `IntegrityError` to `409`.
- **Mirror**: `src/commerce/router.py:52-91` and `src/commerce/router.py:274-313`.
- **Validate**: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`

### Task 3: Backend unit tests (`tests/test_payment_with_order.py`)
- **Action**: Write `unittest` tests covering:
  - Fixed numeric order discount only, percentage payment discount only, and combined stacking (fixed first, then percentage).
  - Boundary clamping (negative discount, >100% discount, discount exceeding gross total → `final_payable == 0`).
  - Atomic rollback when `_validate_order` raises `MaxOpenOrderError` / `NoEnoughBalanceError` (verifying no orphaned payment is committed).
  - `create_payment` succeeding when `db_payment_account` is `None`.
- **Mirror**: `tests/test_subscription.py`.
- **Validate**: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`

### Task 4: Frontend discount utility & API wiring
- **Action**:
  1. Add `paymentWithOrder: 'payments/with-order'` to `../EloraVPNManagerPanel/src/components/httpService/api.js`.
  2. Create `../EloraVPNManagerPanel/src/pages/payments/add_edit/discountUtils.js` mirroring the backend formula (`grossTotal`, `serviceDiscount`, `fixedDiscount`, `discountPercent` → `{ afterFixed, percentDiscountAmount, totalDiscount, finalPayable }`) and add unit tests in `discountUtils.test.js`.
- **Mirror**: `../EloraVPNManagerPanel/src/utils/index.js` pure utility style.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel test --watchAll=false src/pages/payments/add_edit/discountUtils.test.js`

### Task 5: Unified Payment & Order form + descriptive pickers + validation
- **Action**:
  1. Update `../EloraVPNManagerPanel/src/pages/payments/add_edit/AddEdit.js`:
     - Add a clear mode selector at the top when creating: **Payment + Order** (default) vs **Standalone Payment** (e.g., wallet top-up / existing order payment). When editing an existing payment, stay in Payment Edit mode.
     - Allow switching the selected user cleanly (keep `UserSelect` editable during creation; show read-only badge only when editing a locked payment) and reset dependent order/account selections safely when user changes (fixing the null-dereference bug when clearing Order).
     - Upgrade **Payment Account** `Autocomplete` to display `{bank_name} - {owner_name} {owner_family} ({card_number})` (gracefully handling missing optional fields).
     - Upgrade **Order** `Autocomplete` (in Standalone mode) to display `#{id} | {service.name} | {price} | {status} | {GB} GB`.
     - In **Payment + Order** mode, include Service selector, Account selector (optional renew vs new), Order fixed numeric discount (`extra_discount`), Payment percentage discount (`discount_percent`, 0–100%), Payment Account, Paid Date, Method, Status, Verify checkbox, and a live **Price Breakdown** card (Gross → Service Discount → Order Fixed Discount → Payment % Discount → Final Payable).
     - In **Standalone Payment** mode, include optional Payment percentage discount (`discount_percent`) that computes net `total` from entered base amount.
     - Strengthen `yup` validation (`user_id > 0`, `total >= 0`, `discount_percent` 0–100, `extra_discount >= 0`, required `method`/`status`) and fix labels (`Paid Date`, `Method`, `Cancel`) and helper text explaining why fields are locked on completed/canceled records.
  2. Update `../EloraVPNManagerPanel/src/pages/payments/add_edit/index.js` to use `maxWidth="md"`.
- **Mirror**: `../EloraVPNManagerPanel/src/pages/payments/add_edit/AddEdit.js` & `../EloraVPNManagerPanel/src/pages/orders/add_edit/AddEdit.js` Formik + MUI patterns.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel build`

### Task 6: Consolidate `/payments` page entry buttons
- **Action**: Update `../EloraVPNManagerPanel/src/pages/payments/index.js` to replace the three overlapping buttons (`Create`, `Order`, `Order-V2`) with a single primary button (`New Payment / Order`) opening the unified modal, and ensure newly created payment rows immediately appear in the grid (`createRow(res.data.payment || res.data)`). Remove unused `AddEditOrder` and `AddEditOrderV2` imports/refs from `/payments/index.js`.
- **Mirror**: `../EloraVPNManagerPanel/src/pages/payments/index.js`.
- **Validate**: `yarn --cwd ..\EloraVPNManagerPanel lint` and `yarn --cwd ..\EloraVPNManagerPanel build`

## Validation
```powershell
# Backend tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Frontend unit tests, lint, and production build
yarn --cwd ..\EloraVPNManagerPanel test --watchAll=false
yarn --cwd ..\EloraVPNManagerPanel build
```

## Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Discount stacking order (fixed order discount first vs. percentage payment discount first) may differ from admin expectation | Medium | Use clear, industry-standard order (service discount → fixed order discount → percentage payment discount) and display the live step-by-step breakdown in the form; confirm with user before coding. |
| `create_transaction` inside `service.py` calls `db.commit()` directly, which would break atomicity if reused blindly | High | In `create_payment_with_order`, create `Transaction` rows and update `db_user.balance` with `db.flush()` inside the single transaction, commit once at the end, and send notifications only after commit succeeds. |
| Existing `Payment` records edited with `payment_account_id = 0` or `None` | Low | Normalize `0` / `None` to `None` cleanly in backend and frontend. |

## Acceptance
- [ ] All tasks complete
- [ ] Validation passes (backend `unittest` + frontend `test` & `build`)
- [ ] Patterns mirrored, not reinvented
- [ ] Combined Payment + Order creation is atomic (0 orphaned payments on failure/cancel)
- [ ] Fixed order discount and percentage payment discount compute identically on backend and frontend
