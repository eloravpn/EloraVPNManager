# Customer Guide Implementation Plan

**Goal:** Finish step 3 of the bilingual help: every customer page in English and Persian, linked from the main README.

**Spec:** [2026-12-24-bilingual-help-design.md](../specs/2026-12-24-bilingual-help-design.md). Executed inline, on top of `claude/operator-help`.

## Global constraints

- Every Elora installation shows this same guide. A value the operator can change (free test, channel, videos, reminders, deletion, reward amounts) is never stated as a fact: "the bot shows", "if it is offered".
- Use the bot's words in Persian: سرویس، بسته، حجم، بسته رزرو، لینک اشتراک. Not the operator words اکانت، پلن، ترافیک، زون.
- Quote captions exactly. No steps for a named VPN app: the repo has none, and the videos show them.
- Customer pages link only to customer pages. No `/game`, no online payment.

## Pages, in reading order

`/guide` opens the first page, so the order matters.

| Page | Covers |
|---|---|
| `get-started` | `src/telegram/user/user_handlers.py` |
| `buy` | `src/telegram/user/purchase.py` |
| `top-up` (exists) | unchanged; gets related pages |
| `connect` | `src/subscription/` |
| `renew` | `src/telegram/user/purchase.py`, `src/telegram/user/user_handlers.py` |
| `manage-a-service` | `src/telegram/user/rename_handlers.py`, `src/telegram/user/history_handlers.py`, `src/telegram/user/user_handlers.py` |
| `discounts-and-invites` | `src/telegram/user/discount_handlers.py`, `src/telegram/user/discount_messages.py`, `src/referral/` |
| `fix-problems` | `src/telegram/user/messages.py` |

## Tasks

- [x] Write the seven new pages in both languages and add them to the manifest.
- [x] Add related pages to `top-up`, and link the help from `README.md`.
- [x] Check captions, numbers and headings by script; run `python scripts/check_help.py --base origin/main`.
- [x] Fresh reviewer checks every claim against the code; fix what is confirmed.
- [x] Help tests, `CI=true yarn build`, then open `/guide` at phone width in both languages.
