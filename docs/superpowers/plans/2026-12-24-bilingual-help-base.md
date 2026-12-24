# Bilingual Help, Step 1 (Base) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Help files in English and Persian that open in the panel and from the bot, with a CI check that fails when a feature changes without its help.

**Architecture:** Markdown and one JSON manifest live in `docs/help`. A Node script copies them into the panel build, where one lazy-loaded page shows them at `/help` (operators, login) and `/guide` (customers, no login). A standard-library Python script checks the tree and the pull request diff.

**Tech Stack:** Python 3.9 `unittest`; React 18, CRA 5, MUI 5, Jest 27; `markdown-to-jsx` 9.12.0.

**Spec:** `docs/superpowers/specs/2026-12-24-bilingual-help-design.md`

This plan covers step 1 of the spec. Steps 2 (operator pages) and 3 (customer pages) get their own plans, written once this base is merged.

## Global Constraints

- Python 3.9: no `match`, no `X | Y` unions at runtime. Check script: standard library only.
- `markdown-to-jsx` pinned to exactly `9.12.0`, imported from its main entry (`import Markdown from 'markdown-to-jsx'`). Jest 27 cannot resolve the `/react` entry.
- Never hand-edit `panel/yarn.lock`; Yarn 1 writes it. If `yarn` is missing, use `corepack yarn`.
- Never edit `.env` files. No Alembic revision is needed.
- Public repo: no real prices, card numbers, hostnames, customer data or production figures.
- Persian operator pages keep panel labels in English; customer pages quote bot captions exactly.
- Panel UI stays English and left-to-right. `dir` and `lang` go on the help area only.
- No images in help. Default language is `fa`.
- Backend tests here: `../../../.venv/Scripts/python.exe -m unittest ...` (the system Python has no `telebot`).

## Review Focus

- A mistyped or old help address: the server answers with the panel's HTML and status 200; the reader sees "not found", never raw HTML. (Task 4)
- Files checked out with Windows line endings: the Persian wrapper is still recognised and removed. (Tasks 1 and 4)
- Switching language or page quickly: a slow earlier response never replaces the newer page. (Task 4)
- A help address saved as blank, spaces or without `https://`: that button is left out and the message still sends. (Task 6)
- A covered source file is deleted or renamed: it still counts as a change that needs its help. (Task 2)

## Files

| File | Responsibility |
|---|---|
| `docs/help/manifest.json` | pages, order, titles, covered code, excluded, pending |
| `docs/help/README.md`, `CONTRIBUTING.md` | GitHub entry; writing rules and templates |
| `docs/help/{en,fa}/...` | two sample pages in each language |
| `scripts/check_help.py`, `tests/test_check_help.py` | the check and its tests |
| `panel/scripts/copy-help.js` | copies `docs/help` into `panel/public/help-content` |
| `panel/src/pages/help/helpContent.js` | loading and pure text/link helpers |
| `panel/src/pages/help/Article.js` | Markdown to panel elements |
| `panel/src/pages/help/index.js` | page list, language switch, states |
| `src/telegram/user/keyboard.py`, `src/config.py` | guide button and setting |
| `CLAUDE.md`, `AGENTS.md`, `.claude/skills/run-checks/SKILL.md`, `.github/workflows/ci.yml` | making agents follow it |

---

### Task 1: Prove the Markdown library works in this panel

First because the spec names it as the main unknown.

**Files:**
- Modify: `panel/package.json`, `panel/yarn.lock` (through Yarn)
- Create: `panel/src/pages/help/Article.js`
- Test: `panel/src/pages/help/help.test.js`

**Interfaces:**
- Produces: `Article({ text, lang, linkTo })`. `text` is Markdown without the wrapper; `lang` is `'en' | 'fa'`; `linkTo(href) => string | null` returns a panel address, or `null` for an external link.

- [ ] **Step 1:** In `panel/`: `yarn install --frozen-lockfile`, then `yarn add --exact markdown-to-jsx@9.12.0`. Expected: only that package is new in `package.json` and `yarn.lock`.
- [ ] **Step 2: Write the failing test**

```js
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import Article from './Article';

const show = (text, lang = 'en', linkTo = () => null) =>
  render(
    <MemoryRouter>
      <Article text={text} lang={lang} linkTo={linkTo} />
    </MemoryRouter>
  );

test('a table renders as a table', () => {
  show('| Field | Use |\n|---|---|\n| Bank | Name |');
  expect(screen.getByRole('table')).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: 'Bank' })).toBeInTheDocument();
});

test('Persian is right-to-left and code stays left-to-right', () => {
  const { container } = show('# سلام\n\n```\ninstall.sh\n```', 'fa');
  expect(container.querySelector('article')).toHaveAttribute('dir', 'rtl');
  expect(container.querySelector('article')).toHaveAttribute('lang', 'fa');
  expect(container.querySelector('pre')).toHaveAttribute('dir', 'ltr');
});

test('raw HTML is not rendered', () => {
  const { container } = show('text <img src="x" onerror="alert(1)"> end');
  expect(container.querySelector('img')).toBeNull();
});

test('help links stay in the panel, other links open a new tab', () => {
  show('[Next](next.md) and [Site](https://example.com)', 'en', (href) =>
    href === 'next.md' ? '/help/how-to/next' : null
  );
  expect(screen.getByRole('link', { name: 'Next' })).toHaveAttribute('href', '/help/how-to/next');
  const site = screen.getByRole('link', { name: 'Site' });
  expect(site).toHaveAttribute('target', '_blank');
  expect(site).toHaveAttribute('rel', 'noopener noreferrer');
});
```

- [ ] **Step 3:** `CI=true yarn test --watchAll=false src/pages/help`. Expected: FAIL, cannot find `./Article`.
- [ ] **Step 4: Implement `Article`.** Set `disableParsingRawHTML: true` and override `a`, `pre` and `table` (a horizontally scrolling wrapper). Style through `sx` with `tokens`: links in `tokens.primary`, with `textDecoration: 'underline !important'` because `index.css` removes underlines with `!important`. Body text at least 1.5rem (the root is 10px), line height 1.8, line length at most 75ch.
- [ ] **Step 5:** Run the test again, then `CI=true yarn build`. Expected: 4 tests pass; "Compiled successfully".
  If the library fails in Jest or the build, stop and switch to the spec's fallback (`react-markdown` 8, `remark-gfm`, a Jest transform setting) with the same `Article` interface and tests, and report the switch.
- [ ] **Step 6: Commit** `feat: render help Markdown in the panel`

---

### Task 2: Help files and the check

**Files:**
- Create: `docs/help/manifest.json`, `docs/help/README.md`, `docs/help/CONTRIBUTING.md`, `scripts/check_help.py`
- Create: `docs/help/{en,fa}/operators/how-to/verify-a-top-up.md`, `docs/help/{en,fa}/customers/top-up.md`
- Test: `tests/test_check_help.py`

**Interfaces:**
- Produces:
  - Manifest: `{ "pages": [{ "path", "audience", "type", "title": {"en","fa"}, "covers": [] }], "excluded": [{ "path", "reason" }], "pending": [{ "path", "page" }] }`. `audience` is `operators | customers`; `type` is `getting-started | how-to | reference | concepts | guide` (`guide` for customer pages).
  - `check_tree(root: Path, files: List[str]) -> List[str]`: problems, empty when fine. `files` are repo-relative with `/`.
  - `check_diff(changed: List[str], manifest: dict, base_manifest: Optional[dict], waived: bool) -> List[str]`
  - `parse_reasons(log: str) -> Tuple[List[str], bool]`: the reasons, and whether an empty one was found.
  - `main(argv: Optional[List[str]] = None) -> int`: `--base REF` is optional; without it only the tree is checked. Returns 0 or 1 and prints one problem per line.

- [ ] **Step 1: Write the failing tests.** `setUp` builds a valid tree in a temporary folder: one page `operators/how-to/a` covering `src/topup/` in both languages, `src/utils/` excluded, `src/jobs/` pending. Each test changes one thing and asserts that exactly one problem names the path, except where noted:

| Test | Change | Expected |
|---|---|---|
| `test_valid_tree` | none | `[]` |
| `test_missing_language` | delete the `fa` file | names `fa/operators/how-to/a.md` |
| `test_file_not_in_manifest` | add `en/operators/how-to/b.md` | names it |
| `test_heading_levels_differ` | `fa` has an extra `##` | names the page |
| `test_heading_inside_code_is_ignored` | `# x` inside a fenced block, `en` only | `[]` |
| `test_wrapper_needs_blank_lines` | no blank line after `<div dir="rtl">` | names the `fa` file |
| `test_crlf_files_pass` | rewrite both files with `\r\n` | `[]` |
| `test_image_rejected` | `![x](x.png)` in both | one problem per file |
| `test_broken_link` | `[x](gone.md)` in both | one problem per file |
| `test_anchor_link_rejected` | `[x](a.md#part)` in both | one problem per file |
| `test_customer_page_cannot_link_to_operator_page` | a customer page links to `a` | names the customer files |
| `test_uncovered_file` | add `src/new_feature/router.py` | names it |
| `test_top_level_file_is_checked` | add `src/extra.py` | names it |
| `test_test_files_ignored` | add `panel/src/pages/x/x.test.js` | `[]` |
| `test_excluded_needs_reason` | empty reason | names `src/utils/` |

  For `check_diff`:

```python
HELP = "docs/help/{}/operators/how-to/a.md"

def test_code_without_help_fails(self):
    problems = check_diff(["src/topup/flow.py"], self.manifest, self.manifest, False)
    self.assertEqual(len(problems), 1)
    self.assertIn("operators/how-to/a", problems[0])

def test_code_with_one_covering_page_passes(self):
    changed = ["src/topup/flow.py", HELP.format("en"), HELP.format("fa")]
    self.assertEqual(check_diff(changed, self.manifest, self.manifest, False), [])

def test_one_language_fails_unless_waived(self):
    changed = [HELP.format("fa")]
    self.assertEqual(len(check_diff(changed, self.manifest, self.manifest, False)), 1)
    self.assertEqual(check_diff(changed, self.manifest, self.manifest, True), [])

def test_pending_code_needs_no_page(self):
    self.assertEqual(check_diff(["src/jobs/x.py"], self.manifest, self.manifest, False), [])

def test_pending_cannot_grow_even_when_waived(self):
    head = copy.deepcopy(self.manifest)
    head["pending"].append({"path": "src/new/", "page": "x"})
    self.assertEqual(len(check_diff([], head, self.manifest, True)), 1)
    self.assertEqual(check_diff([], head, None, False), [])  # first pull request

def test_reasons(self):
    self.assertEqual(parse_reasons("Help-Not-Needed: rename only\n"), (["rename only"], False))
    self.assertEqual(parse_reasons("Help-Not-Needed: \n"), ([], True))
```

  End to end, in a temporary git repo with a `base` branch, call `main(["--base", "base"])`:
  - `test_deleted_source_needs_help`: a commit deletes `src/topup/flow.py`. Returns 1.
  - `test_renamed_source_needs_help`: a commit moves it to `src/utils/flow.py`. Returns 1.
  - `test_trailer_waives`: the same change with trailer `Help-Not-Needed: internal move`. Returns 0 and prints the reason.
  - `test_empty_trailer_fails`: an empty reason. Returns 1.

- [ ] **Step 2:** `python -m unittest tests.test_check_help`. Expected: FAIL, no module `scripts.check_help`.
- [ ] **Step 3: Implement `scripts/check_help.py`.** Decisions:
  - Files to check: `git ls-files --cached --others --exclude-standard`, keeping those that exist, under `src/` or `panel/src/pages/`, plus `install.sh` and `panel/src/layout/MenuConfig.js`. Ignore `*.test.js` and anything not ending in `.py`, `.js` or `.sh`.
  - Changed files: `git diff --name-only --no-renames BASE...HEAD`, so a rename counts as a deletion plus an addition.
  - Trailers: `git log --format=%(trailers:key=Help-Not-Needed) BASE..HEAD`.
  - Base manifest: `git show BASE:docs/help/manifest.json`; `None` when it does not exist there.
  - Run git with argument lists, never a shell string. Read files as UTF-8 and write UTF-8 to stdout, so Persian titles do not crash on Windows.
  - Failure messages say what to do: update a named page, or add `Help-Not-Needed: <reason>` as the last block of a commit message.
- [ ] **Step 4: Write the manifest.** Two pages, both with `covers` beginning `src/topup/`:
  - `operators/how-to/verify-a-top-up`, also `src/telegram/topup/` and `panel/src/pages/payments/`; titles "Verify a top-up" / "بررسی و تأیید شارژ حساب".
  - `customers/top-up`, type `guide`; titles "Top up your balance" / "افزایش موجودی".

  `excluded`, each with its reason from the spec: `src/migration/`, `src/utils/`, `src/monitoring/`, `src/__init__.py`, `src/database.py`, `src/db_config.py`, `src/exc.py`, `src/logger.py`, `panel/src/pages/components/`, `panel/src/pages/help/`, `panel/src/pages/Test.js`.

  `pending`: every other path in the spec's folder table, `install.sh`, `panel/src/layout/MenuConfig.js`, and one entry per remaining `panel/src/pages/` folder, each naming its planned page.
- [ ] **Step 5: Write the pages** from the code, not from memory. Sources: `src/topup/` (`messages.py`, `flow.py`, `service.py`, `admin.py`, `bonus.py`, `receipt.py`), `src/telegram/topup/handlers.py`, `panel/src/pages/payments/`.
  - Operator page: both ways to decide (receipt bot card and Payments page), adjusting the amount, rejecting with a reason, the bonus, `/pending`, and what the customer is told.
  - Customer page: «💰 افزایش موجودی», destination, amount, receipt as a photo or PDF up to 10 MB, waiting, cancelling, and what to do after a rejection.
  - `CONTRIBUTING.md`: the spec's templates and language rules, how to add a page, the check command and the waiver. Tell writers to keep `Help-Not-Needed` in the same final block as `Co-Authored-By`; a blank line between them stops git reading it.
- [ ] **Step 6:** Run `python -m unittest tests.test_check_help` and `python scripts/check_help.py`. Expected: all pass; the script prints no problems and exits 0.
- [ ] **Step 7:** Format both Python files with Black. **Commit** `feat: help files with a coverage check`

---

### Task 3: Make agents follow it

**Files:**
- Modify: `.github/workflows/ci.yml`, `CLAUDE.md`, `.claude/skills/run-checks/SKILL.md`
- Create: `AGENTS.md`

**Interfaces:**
- Consumes: `python scripts/check_help.py [--base REF]` from Task 2.

- [ ] **Step 1:** In the `backend` job, set `fetch-depth: 0` on checkout and add this before the dependency install, so it fails fast:

```yaml
      - name: Check help docs
        run: |
          if [ -n "$GITHUB_BASE_REF" ]; then
            python scripts/check_help.py --base "origin/$GITHUB_BASE_REF"
          else
            python scripts/check_help.py
          fi
```

  `GITHUB_BASE_REF` is set by GitHub only on pull requests. Do not put `${{ }}` expressions in `run`.
- [ ] **Step 2:** Add to `CLAUDE.md` under Rules, and the check command under Commands:

> - Help is part of the feature. When you change what an operator or customer sees or does, update its page in `docs/help/en` **and** `docs/help/fa` in the same pull request. New feature: add a page and a manifest entry. Read `docs/help/CONTRIBUTING.md` first.
> - Run `python scripts/check_help.py --base origin/main` before pushing. Only when nothing visible changes, add the commit trailer `Help-Not-Needed: <reason>`. Never add to `pending` or `excluded` to make the check pass.

- [ ] **Step 3:** `AGENTS.md`: a heading and one instruction, to read and follow `CLAUDE.md`, which is the only copy of the rules, including the help rule. Add the check to the backend list in the `run-checks` skill.
- [ ] **Step 4: Prove it.** In a temporary commit, add a comment to `src/topup/flow.py`, run the check with `--base HEAD~1`, and expect exit 1 naming the two pages. Then remove that commit with `git reset --hard HEAD~1`, only after `git status` shows nothing else uncommitted.
- [ ] **Step 5: Commit** `ci: fail pull requests that skip the help`

---

### Task 4: Help pages in the panel

**Files:**
- Create: `panel/scripts/copy-help.js`, `panel/src/pages/help/helpContent.js`, `panel/src/pages/help/index.js`
- Modify: `panel/package.json` (`"prestart"` and `"prebuild"`: `node scripts/copy-help.js`), `panel/.gitignore` (`/public/help-content`), `panel/src/routes/index.js`, `panel/src/layout/MenuConfig.js`
- Test: `panel/src/pages/help/help.test.js`, `panel/src/layout/MenuConfig.test.js`

**Interfaces:**
- Consumes: `Article` (Task 1); the manifest shape (Task 2).
- Produces:
  - `stripWrapper(text) => string`
  - `linkFor(fromPath, href, pages) => string | null`
  - `loadManifest() => Promise<object>`, `loadPage(lang, path) => Promise<string>`
  - `HelpPage({ audience })`, the default export of `pages/help`

- [ ] **Step 1: Write the failing tests** in `help.test.js`. Mock `global.fetch`, set `window.appConfig = { BASE_PREFIX: 'elora' }`, and clear `localStorage` before each test.

```js
test('wrapper is removed, also with Windows line endings', () => {
  expect(stripWrapper('<div dir="rtl">\r\n\r\n# الف\r\n\r\n</div>\r\n').trim()).toBe('# الف');
  expect(stripWrapper('# A').trim()).toBe('# A');
});

test('links between help files become panel addresses', () => {
  const pages = [
    { path: 'operators/how-to/a', audience: 'operators' },
    { path: 'operators/reference/b', audience: 'operators' },
    { path: 'customers/top-up', audience: 'customers' }
  ];
  const from = 'operators/how-to/a';
  expect(linkFor(from, '../reference/b.md', pages)).toBe('/help/reference/b');
  expect(linkFor(from, '../../customers/top-up.md', pages)).toBe('/guide/top-up');
  expect(linkFor(from, 'https://example.com', pages)).toBeNull();
});
```

  Rendered through `MemoryRouter`, with a manifest holding one page per audience:
  - `/guide` lists the customer page, does not show the operator page's title, and has no link to `/help`, `/login` or `/`.
  - `/guide` first loads `/static/help-content/fa/...`; pressing "English" loads the `en` file for the same page and stores the choice.
  - `/guide/nope` and `/guide/how-to/a` show "Page not found" and never fetch a `.md` file.
  - A manifest answered with HTML shows "Help could not be loaded" and a Retry button that loads again.
  - A `.md` answered with content starting `<!doctype html` shows the same error, not the HTML.
  - Two page loads where the first resolves last: the second page's text stays on screen.
  - Every fetch uses `{ cache: 'no-cache' }`.

  In `MenuConfig.test.js`: `expect(activePage('/help/how-to/a')).toBe('help')`.
- [ ] **Step 2:** Run the two test files. Expected: the new tests FAIL.
- [ ] **Step 3: Implement `copy-help.js`:** remove `panel/public/help-content`, then copy `docs/help` there. Exit non-zero with a clear message when `docs/help` is missing. Resolve paths from `__dirname`.
- [ ] **Step 4: Implement `helpContent.js`.** The base is `''` in development and `/static` otherwise, as in `configProvider.js`, plus `/help-content`. Throw when a response is not ok, the manifest is not valid JSON, or a page starts with `<!doctype` or `<html` in any letter case.
- [ ] **Step 5: Implement `HelpPage`.**
  - Address: `/help/<path without "operators/">` and `/guide/<path without "customers/">`. The bare address shows the audience's first page.
  - Language: `useLocalStorage('helpLang', 'fa', -1)`; `-1` keeps it past the hook's default expiry.
  - The list is a `nav` in manifest order, grouped by `type` for operators and flat for customers, with the current page marked by `aria-current="page"`. Below `md` it collapses behind a button above the article.
  - Interface words exist in both languages in one small object in this file. Set `dir` and `lang` on the page's root element, not on `document`.
  - On a page change, scroll to the top and move focus to the article.
- [ ] **Step 6: Routes and menu.** Load with `React.lazy` inside `Suspense`. Put `help/*` inside `Layout` and `PrivateRoute`; put `/guide/*` next to `/login`, outside both. Add `{ title: 'Help', icon: 'help', page: 'help' }` after Settings.
- [ ] **Step 7: Route tests.** Export the routes' existing default component as it is and render it in `MemoryRouter`: `/help` without a stored token shows the login page; `/guide` without a token shows the guide.
- [ ] **Step 8:** `CI=true yarn test --watchAll=false`, then `CI=true yarn build`. Expected: both pass, and `build/help-content/manifest.json` exists.
- [ ] **Step 9: Commit** `feat: help pages for operators and customers`

---

### Task 5: Look at it running

- [ ] **Step 1:** Serve the build the way production does: copy `panel/build` to a temporary `static/` and use the backend, or an equivalent static server that answers unknown paths with `index.html`. Remove the copy afterwards; `static/` must not be committed.
- [ ] **Step 2:** Check `/guide` and `/help` in both languages at 375px and 1280px: the page scrolls to the end (`body` has a fixed height), tables scroll inside themselves, Persian lists and numbers read correctly, links are visible, the menu highlights Help.
- [ ] **Step 3:** Fix what is wrong, rerun Task 4 step 8, and commit `fix: help page layout` if anything changed.

---

### Task 6: Guide button in the bot

**Files:**
- Modify: `src/config.py`, `src/telegram/user/keyboard.py`, `panel/src/pages/settings/add_edit/Telegram.js`, `tests/test_phase2_purchase.py`
- Test: `tests/test_help_keyboard.py`

**Interfaces:**
- Produces: `config.CUSTOMER_GUIDE_URL` (default `""`); `BotUserKeyboard.help_links()` returns `InlineKeyboardMarkup` or `None`.

- [ ] **Step 1: Write the failing tests**, patching the five values on `src.config`:

```python
def test_guide_button_is_its_own_last_row(self):
    rows = self.rows(IPHONE="https://t.me/x/1", ANDROID="https://t.me/x/2",
                     GUIDE="https://help.example.com/guide")
    self.assertEqual([[b.text for b in r] for r in rows],
                     [["آیفون", "اندروید"], ["📖 راهنمای کامل"]])

def test_unusable_addresses_are_left_out(self):
    rows = self.rows(IPHONE="", ANDROID=None, WINDOWS="   ", MAC=" https://t.me/x/4 ",
                     GUIDE="help.example.com")
    self.assertEqual([[(b.text, b.url) for b in r] for r in rows],
                     [[("مک", "https://t.me/x/4")]])

def test_no_address_means_no_keyboard(self):
    self.assertIsNone(self.keyboard())
```

  `HelpLinksTest` in `test_phase2_purchase.py` expects a keyboard while every address is empty. Patch `IPHONE_HELP_POST_URL` there with a value, and keep its assertions.
- [ ] **Step 2:** Run both files. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** A usable address starts with `http://` or `https://` after trimming. The caption `"📖 راهنمای کامل"` goes in `captions.py` as `FULL_GUIDE`. Rows stay iPhone and Android, Windows and Mac, then the guide.
- [ ] **Step 4:** Add `CUSTOMER_GUIDE_URL` to the settings form (schema, initial values, field after the Mac address). Label: "Customer guide URL". Helper: "ex: https://yourdomain.com/guide. Customers will see this domain. Leave empty for no button. Restart to apply."
- [ ] **Step 5:** `src/telegram/user/` and the settings page are still `pending`, so the check asks for no page here. Run the backend suite, the panel tests and the build. Expected: all pass.
- [ ] **Step 6: Commit** `feat: open the customer guide from the bot`

---

### Task 7: Review and hand over

- [ ] **Step 1:** Run the `backend-design:security-reviewer` agent on the branch diff (required by `CLAUDE.md` for Telegram handlers). Point it at the public `/guide` page, the Markdown rendering, link handling and the CI step. Fix confirmed problems.
- [ ] **Step 2:** Run every CI command once more, and `python scripts/check_help.py --base origin/main`. Expected: all pass.
- [ ] **Step 3:** Give the owner the two Persian pages to read, and check one Persian page on GitHub after the branch is pushed. Pushing and opening the pull request need the owner's go-ahead.
- [ ] **Step 4:** Tell the owner the two steps only they can do: make the `backend` check required on `main`, and set the guide address after step 3 of the spec ships.
