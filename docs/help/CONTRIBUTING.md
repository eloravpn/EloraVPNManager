# Writing help

For coding agents and people. Help is part of the feature: a pull request that changes what an operator or a customer sees or does also changes the help, in both languages. CI checks this.

## When you change a feature

1. Look in [manifest.json](manifest.json) for the pages whose `covers` includes the files you changed.
2. Update at least one of them, in `en/` **and** `fa/`.
3. Run `python scripts/check_help.py --base origin/main`. It compares commits, so commit first.

## When you add a feature or a page

1. Create the same path under `en/` and `fa/`, from the template below.
2. Add one entry to `pages` in the manifest. The order there is the order readers see. `type` is `getting-started`, `how-to`, `reference` or `concepts` for operators, and `guide` for customers.
3. List the code in `covers`: a folder ending in `/`, or one exact file.
4. If the code was in `pending`, remove it from there. `pending` may only shrink.

`excluded` is for internal code with nothing to see, and each entry says why. Never use `pending` or `excluded` to get past the check.

## When no help is needed

Only when nothing visible changes, for example a refactor, add this to a commit message:

```
Rename a helper

Help-Not-Needed: internal rename, nothing visible changes
Co-Authored-By: Name <name@example.com>
```

Keep it in the last block, together with lines such as `Co-Authored-By`. With a blank line between them, git does not read it. It applies to the whole pull request, and the reason is printed in the CI log.

## What to write

- Write from the code and the screen, never from memory or the README. Do not describe anything the product does not do.
- Use short sentences and common words. Start each step with the action.
- Never use real prices, card numbers, hostnames, customer data or production figures. This repository is public. Say when example numbers are invented.
- No images and no HTML. Link to whole pages (`other-page.md`), not to a part of one. Customer pages link only to customer pages.

## Languages

- Both languages have the same headings, at the same levels, in the same order.
- Persian operator pages keep panel labels in English, exactly as on screen and in bold, with the Persian meaning the first time.
- Customer pages quote the bot's Persian captions exactly, in «». English pages add the meaning in brackets.
- A Persian file starts with `<div dir="rtl">` and ends with `</div>`, with a blank line inside each. GitHub needs this to show it right-to-left.

## Templates

Each page starts with a `#` title and one or two sentences that say what it is for. It ends with "Related pages", once there are any.

| Type | Sections |
|---|---|
| How-to, customer guide | Before you start; numbered steps; check that it worked; if something goes wrong |
| Reference | Fields and columns; actions; rules and limits |
| Getting started | One path from start to a working result, in numbered steps |
| Concepts | The idea; how the parts relate; an example |
