# Operator Help Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every operator page in the inventory exists in English and Persian and matches the code.

**Architecture:** Pages are Markdown in `docs/help/{en,fa}/operators/`, listed in `docs/help/manifest.json`. Each task reads one area's code, writes its pages, and moves that code from `pending` to the `covers` of the new pages. No product code changes.

**Tech Stack:** Markdown, JSON, `scripts/check_help.py`.

**Spec:** `docs/superpowers/specs/2026-12-24-bilingual-help-design.md`, step 2.

## Global Constraints

- `docs/help/CONTRIBUTING.md` sets the templates and language rules.
- Write from the code and screen, never from the README. Do not describe load balancing, failover or online payment as features.
- Public repo: no real prices, card numbers, hostnames, customer data or production figures. Invented numbers are marked as invented.
- A problem found in the product is reported to the owner, not fixed here, and the page describes what really happens.
- `pending` only shrinks. After Task 6 it is empty, unless code can only be explained by a customer page (step 3).

## Review Focus

- A button, field or status quoted in a page that is not on the screen: every quoted label must be found in the code.
- Money actions described as reversible when they are not, or the reverse.
- Two pages that disagree about the same rule.
- Persian that has the same headings but says something different from the English.
- A default or limit written as fixed when it is a setting.

## Each task

- [ ] Read the panel page, its form, the backend service and the related job.
- [ ] Write the pages in both languages and add them to the manifest, in menu order.
- [ ] Remove the covered code from `pending`.
- [ ] Check that each bold label and each «caption» is in the source.
- [ ] Run `python scripts/check_help.py`. Expected: exit 0.
- [ ] Commit.

### Task 1: Sales

Reference: `orders`, `payments`, `transactions`, `money-report`, `services`. How-to: `create-renew-and-complete-an-order`, `correct-or-refund`. Concept: `customers-orders-and-money`.
Code: `src/commerce/`, `panel/src/pages/{orders,payments,transactions,reports,services}/`.

### Task 2: Customers

Reference: `users`, `accounts`. How-to: `help-a-customer`. Concept: `life-of-an-account`.
Code: `src/users/`, `src/accounts/`, `panel/src/pages/{users,accounts}/`.

### Task 3: Servers

Reference: `zones`, `hosts`, `inbounds`, `inbound-configs`. How-to: `add-a-server`. Concept: `servers-and-configs`.
Code: `src/{hosts,middleware,inbounds,inbound_configs}/`, `panel/src/pages/{zones,hosts,inbounds,inbounds_configs}/`.

### Task 4: Discounts and messages

Reference: `discount-codes`, `notifications`, `campaigns`, `auto-messages`. How-to: `run-a-discount`, `send-a-campaign`, `set-up-automatic-messages`, `set-up-invite-friends`.
Code: `src/{discount,notification,campaign,auto_message,referral}/`, `panel/src/pages/{discounts,notifications,campaigns,auto_messages}/`.

### Task 5: Getting started and settings

Getting started: `install-and-update`, `first-setup`, `tour-of-the-panel`. Reference: `dashboard`, `settings`.
Code: `install.sh`, `src/{admins,config_setting,system}/`, `src/config.py`, `panel/src/layout/MenuConfig.js`, `panel/src/pages/{login,dashboard,settings,helps}/`.

### Task 6: Bots and background work

Reference: `admin-and-payment-bots`, `customer-bot`, `subscription-link`, `automatic-jobs`. How-to: `use-the-payment-bot`.
Code: `src/telegram/`, `src/messages.py`, `src/subscription/`, `src/jobs/`, `src/club/`.

### Task 7: Check the whole set

- [ ] Every page is linked from at least one other page or the panel list; related pages link both ways where useful.
- [ ] A fresh reviewer compares the pages with the code, using Review Focus. Fix confirmed problems once.
- [ ] View one long table page in both languages at 375 px and 1280 px.
- [ ] Run `python scripts/check_help.py --base origin/main` and every other CI command.
- [ ] Ask the owner to read the Persian text before merging.
