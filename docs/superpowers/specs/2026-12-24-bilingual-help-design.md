# Bilingual help for operators and customers

Date: 2026-12-24. Status: waiting for the owner's approval.

## Intent

One set of help files in the repo, in Persian and English, for the people who run Elora and the customers who buy from it. It is readable on GitHub and inside the panel, covers every feature, and stays current because a pull request that changes a feature without its help fails a check.

**Assumptions to confirm** (inferred, not stated by the owner):
- The purpose is that a team can run Elora, and customers can serve themselves, without asking the owner.
- "Agentic" means written and maintained by coding agents. The files are plain Markdown with a JSON index, so agents can also read them to learn the product.

## Goals

- Every item in the inventory below has a page in both languages.
- Operators open help from the panel menu. Customers open their guide from the bot, without logging in.
- Help shown in the panel is from the same version as the installed panel.
- Coding agents cannot quietly skip the help: the omission shows as a failed check or a written reason.

## Non-goals

- Search, comments, editing help in the panel, a separate documentation site, more languages.
- API reference and developer architecture docs. FastAPI already generates the API reference.
- Screenshots. They go stale fastest and would be needed twice. The check rejects images for now.
- Translating the panel itself; it stays English and left-to-right.

## What would make this a failure

- Help that describes something the product does not do. Pages are written from the code, never from the README, whose load balancing and failover claims are unverified. Online payment was dropped by the owner and is not documented as a feature.
- A check so noisy that everyone learns to bypass it.
- Real prices, card numbers, hostnames, customer data or production figures in this public repo. Examples use invented values.

## Approaches

| Approach | Trade-off |
|---|---|
| **A. Built into the panel (picked by the owner)** | Same version as the panel, no installer change. Adds one library; a text fix on a live server needs a release. |
| B. Served by the backend | Lighter customer pages, but two displays to maintain and release packaging changes. |
| C. Separate documentation site | Best search, but not in the panel, can differ from the installed version, one more site to host. |

## Files

```
docs/help/
  README.md        for GitHub: what this is, links to both languages
  CONTRIBUTING.md  writing rules and page templates, for agents and people
  manifest.json    the index: pages, titles, order, and the code each page covers
  en/operators/{getting-started,how-to,reference,concepts}/*.md
  en/customers/*.md
  fa/              the same paths
```

The structure follows Diataxis: tutorials, how-to guides, reference and explanation are kept apart.

**Manifest.** One entry per page; it drives the panel navigation and the check:

```json
{
  "path": "operators/how-to/verify-a-top-up",
  "audience": "operators",
  "type": "how-to",
  "title": { "en": "Verify a top-up", "fa": "..." },
  "covers": ["src/topup/", "panel/src/pages/payments/"]
}
```

- Array order is display order. `covers` holds path prefixes, not patterns.
- `excluded`: code that needs no help, each with a reason (for example `src/migration/`, `src/utils/`).
- `pending`: code whose help is still to come, each as a path prefix and the planned page. Changes under it need no page edit yet. It exists only so the work can land in steps, and must be empty at the end of step 3.

A manifest replaces front matter because GitHub would show front matter as a table, and it would be repeated in each language.

**Page templates**
- How-to: goal in one line, before you start, numbered steps, how to check it worked, if something goes wrong.
- Reference: what the page is for, fields and columns, actions, rules and limits.
- Getting started: one guided path from start to a working result.
- Concept: the idea, how the parts relate, an example.
- Every page ends with related pages.

**Language rules**
- Persian operator pages keep panel labels in English, exactly as on screen, with a Persian explanation.
- Customer pages quote the bot's Persian captions exactly. English customer pages give the caption and its meaning.
- Persian files start with `<div dir="rtl">` and end with `</div>`, so GitHub shows them right-to-left.
- Both languages have the same heading levels in the same order.

## Inventory (about 45 pages per language)

- **Getting started (3):** install and update; first setup; a tour of the panel.
- **How-to (10):** verify a top-up; create, renew and complete an order; correct or refund; add a server; run a discount; send a campaign; set up automatic messages; set up invite friends; help a customer (ban, replace link, cancel a reserve); use the receipt bot.
- **Reference (21):** the 17 menu pages (Dashboard, Users, Accounts, Orders, Payments, Transactions, Money Report, Services, Discount Codes, Notifications, Campaigns, Auto Messages, Zones, Hosts, Inbounds, Inbound Configs, Settings), including their sub-pages (order details, customer statement, discount results, invite campaign, usage, settings tabs); admin and receipt bots; customer bot; subscription link and page; automatic jobs.
- **Concepts (3):** customers, services, orders and money; zones, hosts, inbounds and configs; the life of an account, including reserves.
- **Customers (8):** get started and the free test; buy; top up; connect; renew or reserve; manage a service; discounts and inviting friends; fix problems.

Where each backend folder is documented:

| Folder in `src/` | Page |
|---|---|
| `accounts`, `users`, `hosts` (and zones), `inbounds`, `inbound_configs`, `discount`, `campaign`, `auto_message`, `notification` | the menu page of the same name |
| `commerce` | Orders, Payments, Transactions, Money Report, Services |
| `topup` | Payments, receipt bot, top-up pages |
| `referral` | invite friends pages |
| `config_setting`, `system` (version), restart | Settings |
| `admins` | first setup (login) |
| `telegram` | bot pages, one prefix per subfolder |
| `subscription` | subscription link and page |
| `jobs` | automatic jobs |
| `middleware` | Hosts (connection to x-ui) |
| `club` | automatic jobs. It runs hourly but has no panel page, so it is described as background work, not offered as a feature |
| `messages.py`, `config.py` | customer bot; Settings |
| `monitoring` | excluded: an endpoint that only stores results, with nothing to see |
| `migration`, `utils`, `database.py`, `db_config.py`, `exc.py`, `logger.py`, `__init__.py` | excluded: internal |

The bot's `/game` command needs `WEB_APP_URL`, which is empty by default. It gets a note in the customer bot reference and stays out of the customer guide.

Page boundaries may change while writing. Coverage may not.

## Panel

- **Build:** a small Node script copies `docs/help` to `panel/public/help-content` (gitignored) from `prestart` and `prebuild`. Create React App cannot import files outside `panel/src`. The repo uses Yarn 1, which runs these hooks, and the release already builds with `yarn build`, so release packaging does not change. The folder is not named `help`, so it cannot clash with the page address.
- **Library:** `markdown-to-jsx` 9.12.0, pinned, from its main entry. It has a CommonJS build, which this panel's Jest needs, and handles tables without a plugin. `react-markdown` is ESM-only and needs a second package for tables. The main entry is deprecated for a future major version, hence the pin. **First plan task:** prove it renders a table in Jest and passes `CI=true yarn build`. Fallback: `react-markdown` 8 with `remark-gfm` and a Jest transform setting.
- **Operators:** a Help item at the end of the menu opens `/help`, behind login: page list grouped by section, article, language switch. On phones the list collapses above the article.
- **Customers:** `/guide` opens without login and outside the panel layout. It lists customer pages only and has no link to the panel.
- **Language:** Persian by default; the choice is remembered in the browser and switching keeps the same page.
- **Direction:** `dir` and `lang` go on the help area only. Code blocks stay left-to-right. The rest of the panel does not change.
- **Rendering:** the loader removes the Persian wrapper lines, and raw HTML is not rendered. Relative `.md` links become panel links. Links are visibly styled, because the panel's global CSS removes underlines and colour.
- **Errors:** page addresses are checked against the manifest before loading, because the server answers a missing file with the panel's own page and status 200. An unknown page shows "not found" with a link to the list; a failed load, including a manifest that is not valid JSON, shows a retry. Help files are fetched with `cache: 'no-cache'`, so an update never shows old help.
- **Weight:** help pages load on demand, so other panel pages do not get heavier.

**Accepted trade-off: the panel's address.** `/guide` is served by the same app as the login page, so a guide address on the panel's domain shows that domain to every customer. An owner who wants to avoid this points a separate domain at the server and forwards only `/guide`, `/guide/*` and `/static/*`. The app also reads `/static/config.json`, which contains the API address: with `CUSTOM_BASE_URL` set, that is the panel's own address.

Keeping operator help behind login is navigation, not secrecy. The files are public on GitHub and under `/static`.

## Bot

- New optional setting `CUSTOMER_GUIDE_URL` (settings are key and value rows, so no migration), next to the four help video fields in Telegram settings. When it holds an `http` or `https` address, the help message gets a guide button under the videos. When it is empty, there is no button.
- The address is not guessed from the subscription domain, because a proxy may forward only the subscription link and customers would get a dead button.
- The help keyboard skips video buttons whose address is empty. They default to empty today, and one invalid button can make Telegram reject the whole message. With no address at all, the message goes out without a keyboard.

## Keeping it current

`scripts/check_help.py`, standard library only, runs in the backend CI job and by hand.

**Always**
- Every manifest page exists in both languages, and every file under `en/` and `fa/` is in the manifest.
- Heading levels match between languages; Persian files have the wrapper with a blank line inside each end (GitHub needs it to render the Markdown); there are no images; relative links resolve.
- Every non-test file in `src/` and `panel/src/pages/`, plus `install.sh` and the panel menu file, matches a prefix that is covered, excluded with a reason, or pending. Checking files, not folders, means a page about one part of the bot cannot hide a new part.

**On pull requests**, comparing with the base branch
- For each changed file under a `covers` prefix, at least one of the pages covering it must change too. Test files do not count.
- A page changed in one language must change in the other.
- `pending` may only shrink (skipped in the first pull request, which has no earlier manifest).
- Exception: a commit with the trailer `Help-Not-Needed: <reason>`. An empty reason fails. The reason is printed in the CI log. It applies to the whole pull request and waives the first two rules, so a wording fix in one language does not need a fake edit in the other.

CI needs full git history for this (`fetch-depth: 0`). The trailer is read from commits, not the pull request text, because editing that text does not run CI again.

**Agent instructions:** `CLAUDE.md` gets the rule and stays the single source. A new `AGENTS.md` points other agents to it. The `run-checks` skill runs the check too.

**Owner step:** `main` is not protected today, so a failed check is visible but does not block merging. To really force it, the owner makes the backend check required in GitHub's branch settings.

**Limits:** the check proves a page was touched, not that it is right; review still matters. Shared code outside the covered folders, such as panel components, does not trigger it. A direct push to `main` skips the comparison, because there is no pull request. An agent can write a weak reason, but not a hidden one.

## Steps

Each step is one pull request that leaves the product working.

1. **Base:** manifest, check, agent rules, Help page, customer route, bot setting, and one real page per audience in both languages. Everything else is `pending`.
2. **Operator help:** all operator pages.
3. **Customer guide:** all customer pages, `pending` empty, link from the main README. The owner sets the guide address after this ships.

Step 1 gets a security review, because it changes a Telegram handler and adds a public page.

## Tests

- Check script: a passing case and a failing case for each rule, on temporary folders and a temporary git repo.
- Bot: guide button present, absent when empty, blank videos skipped. Existing help tests keep passing.
- Panel: a table renders; Persian is right-to-left; `.md` links become panel links; an unknown page is handled; `/guide` opens without login and lists no operator pages; `/help` requires login.
- By hand: both pages on desktop and phone widths, in both languages, and one Persian page on GitHub.
- Content: each page is checked against the code it covers. The owner reads the Persian text before each merge.

## Left to the builder

Component split, exact styling within the panel's existing tokens, wording, and final page boundaries. Persian uses the system font; none is bundled.
