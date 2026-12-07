# Payments Page & Forms Usability Improvements

## Problem
Admin operators managing daily VPN payments and subscriptions on the `/payments` page face a fragmented, error-prone workflow: three overlapping creation flows (`Create`, `Order`, `Order-V2`) with no clear distinction, forms that omit critical context (such as payment account identity, full order details, and user purchase history) and lack support for percentage discounts on payments and fixed numeric discounts on orders, and a payments table that requires opening a full edit modal for routine verification and lacks essential reconciliation filters. Leaving this unsolved causes repeated data-entry mistakes, partial/orphaned payments without linked orders, slow per-transaction handling, and manual balance corrections.

## Evidence
- Observed admin workflow friction: three overlapping entry buttons (`Create`, `Order`, `Order-V2`) where `Order-V2` omits payment account, paid date, and verification fields and commits a payment before the order step is completed.
- Observed form gaps: payment account selector displays only raw card numbers; order selector omits service name, amount, and status; form permits invalid/zero totals and has unclear locked fields and inconsistent labels.
- Observed table friction: no quick-verify action, missing payment account and linked order visibility, cramped user column, and missing filters for verification state, payment account, and date range.
- Direct operator feedback confirming frequent entry errors, high time spent per payment/order entry, balance discrepancies requiring manual fixes, and unmet needs for percentage payment discounts, fixed order discounts, and richer customer context (order count, last purchase, active accounts).
- Quantitative baseline metrics (current average entry time and error rate): TBD — needs validation via admin time-study and support/audit log review.

## Users
- **Primary**: Admin operators who daily record incoming customer payments, apply customer/order discounts, create or renew VPN orders, and verify/reconcile transactions on `/payments`.
- **Not for**: End-user VPN customers, Telegram bot self-service buyers, or external accounting auditors.

## Hypothesis
We believe **redesigning the `/payments` page and unifying the payment + order entry form — with percentage payment discounts, fixed order discounts, clear customer/order history context, and quick table verification** will **reduce entry errors, eliminate orphaned/incomplete records, and speed up daily payment operations** for **admin operators**.
We'll know we're right when **admins complete a combined payment + order entry in under 30 seconds, orphaned payments from aborted two-step flows drop to 0, and routine payment verification takes 1 click instead of opening a full edit modal**.

## Success Metrics
| Metric | Target | How measured |
|---|---|---|
| Combined payment + order entry time | < 30 seconds per entry | Timed observation / admin workflow telemetry (baseline TBD — needs validation via admin time-study) |
| Orphaned/incomplete payments from aborted order creation | 0 | Periodic audit of payments created without intended linked order |
| Routine payment verification effort | 1 click from table | Usability walkthrough / UI interaction count |
| Manual balance/payment correction rate | Measurable reduction vs. baseline (target TBD — needs validation via 2-week pre-launch log audit) | Count of post-creation payment/order edits |

## Scope
**MVP** — Deliver a clear, low-error `/payments` experience for admins:
- Unified creation flow to record a payment and its linked order together in a single guided experience, replacing the confusing `Create` / `Order` / `Order-V2` split.
- Percentage discount support for users during payment entry, with transparent final-amount calculation.
- Fixed (numeric) discount support on orders, with transparent breakdown of subtotal, discounts, and final payable total.
- Customer context summary inside the form showing active account count, total previous order count, last purchase details, current balance, and scannable previous order history.
- Form usability and clarity improvements: descriptive payment account options (card/account label + holder/bank), descriptive order options (service, amount, status), clear validation preventing invalid submissions, clear indication of derived/locked fields, smooth user switching, and clean, consistent field labels.
- Payments table improvements: 1-click quick verify/status action, visible payment account and linked order columns, readable user column, and expanded filters (verification status, payment account, date range, payment status, method, user) with reliable reset.

**Out of scope**
- New online payment gateway integrations — separate business and technical initiative.
- Changes to the Telegram bot or end-user customer portal — primary user is admin operators only.
- Advanced financial reporting, analytics dashboards, or CSV/Excel exports — deferred to a dedicated reporting milestone.
- Changes to admin roles, permissions, or access control — not required to solve the `/payments` usability bottleneck.

## Delivery Milestones
<!-- Business outcomes, not engineering tasks. /plan turns each into a plan. -->
<!-- Status: pending | in-progress | complete -->

| # | Milestone | Outcome | Status | Plan |
|---|---|---|---|---|
| 1 | Unified Payment & Order Entry with Discounts | Admins can record a payment and order together in one guided flow with percentage payment discounts, fixed order discounts, descriptive pickers, and clear validation. | complete | `.claude/plans/payments-page-ux-improvements.plan.md` |
| 2 | Rich Customer & Order Context in Forms | Admins immediately see a selected customer's active account count, total orders, last purchase, balance, and previous order history while creating or editing a payment/order. | complete | `.claude/plans/payments-customer-context.plan.md` |
| 3 | Streamlined Payments Table & Quick Verification | Admins can scan payment accounts and linked orders at a glance, filter by verification state/account/date, and verify payments in one click. | complete | `.claude/plans/payments-table-quick-verify.plan.md` |

## Open Questions
- [ ] Can a percentage discount on payment and a fixed numeric discount on an order be stacked together, and in what order are they calculated (e.g., fixed discount first, then percentage, or mutually exclusive)?
- [ ] In the unified payment + order flow, if order creation fails or is cancelled, should the payment be prevented/rolled back atomically so no orphaned payment is created?
- [ ] Do admins still need a dedicated option to record a standalone payment (e.g., wallet top-up or debt settlement) without creating an order?
- [ ] Does the percentage discount apply only to the current payment, or should it also support a default per-user discount rate saved on the user profile?
- [ ] What baseline error rate and average entry time exist today? (TBD — needs validation via quick admin observation before launch.)

## Risks
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Ambiguous discount stacking rules cause accounting or balance mismatches | Medium | High | Resolve discount calculation order and ledger/balance impact before planning Milestone 1. |
| Partial failure in combined payment + order submission leaves inconsistent financial records | Medium | High | Define atomic or compensating behavior for combined submission as a hard requirement. |
| Removing familiar buttons (`Create`, `Order`, `Order-V2`) temporarily slows existing admins | Low | Medium | Keep entry point naming self-explanatory and validate the new flow with an admin walkthrough before rollout. |
| Packing too much customer info into the form creates visual clutter | Medium | Low | Present key stats (active accounts, order count, last purchase, balance) in a compact summary with expandable order history. |

---
*Status: DRAFT — requirements only. Implementation planning pending via /plan.*
