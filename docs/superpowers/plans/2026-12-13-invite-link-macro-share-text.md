# Invite Link Macro in Share Text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the admin put the invite link anywhere in the message a customer sends to friends, by writing `{invite_link}` in the **Share text** setting.

**Architecture:** Telegram always places the share link's `url` before its `text`. So when the share text contains `{invite_link}`, we send the whole message (link substituted) as `url` and omit `text`. Without the macro the share link is exactly what it is today.

**Tech Stack:** Python 3.9, Pydantic v1, `unittest`; React 18, MUI 5, Formik + Yup, Jest.

**Spec:** The request: "in invite message that Customers can send to your friends it is better to have invite link macro to able the admin change the position of invite link in message." There is no separate spec file.

Note: the **Invite message** setting (bot to customer) already supports `{invite_link}` anywhere. The message customers send to friends is **Share text**, and that is what this plan changes.

## Global Constraints

- The macro is exactly `{invite_link}` and is **optional** in the share text. Making it required would make `load_settings` silently replace every stored share text with the default.
- Without the macro the URL stays `https://t.me/share/url?url=<link>&text=<share text>`.
- With the macro the URL is `https://t.me/share/url?url=<share text with every {invite_link} replaced>`, with no `text` parameter.
- Substitute with plain string replacement. No HTML escaping (the friend would see `&amp;`).
- The share URL stays at most 2048 characters (`MAX_URL_LENGTH`), measured with `LONGEST_INVITE_LINK`.
- No new setting, no migration, no change to `DEFAULT_SHARE_TEXT`, no `{first_name}` in the share text.

## Review Focus

1. The admin glues text to the macro (`join:{invite_link}now`): the link swallows `now`, and the inviter gets no credit. Save is refused (Tasks 1 and 2).
2. Share text starts with `@` (`@elora_bot {invite_link}`): Telegram Desktop ignores such a share link. Save is refused (Tasks 1 and 2).
3. A real client handles a whole message in `url` differently: the friend's draft must show the text with the link where the admin put it. Manual check (Task 2, Step 6).
4. A mistyped macro (`{invite-link}`) or `{first_name}`: sent as literal text, link first. The preview shows exactly that (Task 2).
5. The macro used twice: the link appears twice and both copies count toward the length limit (Task 1).

---

### Task 1: Backend share link and validation

**Files:**
- Modify: `src/referral/settings.py` (`share_url`, `_share_text_fits`)
- Test: `tests/test_referral_settings.py`, `tests/test_campaign_invite.py`

**Interfaces:**
- Produces: `share_url(link: str, share_text: str) -> str` (signature unchanged; `render_invite` needs no edit). The URL shapes in Global Constraints are what Task 2 mirrors.

- [ ] **Step 1: Write the failing tests**

In `tests/test_campaign_invite.py`:

```python
# in TestInviteHelpers
def test_share_url_places_link_at_macro(self):
    link = "https://t.me/elora_bot?start=7"
    url = share_url(link, "قبل {invite_link}\n& {invite_link} بعد")
    query = parse_qs(urlparse(url).query)
    self.assertEqual(query, {"url": [f"قبل {link}\n& {link} بعد"]})

def test_render_invite_uses_macro_in_share_button(self):
    settings = default_settings().copy(update={"share_text": "a {invite_link} b"})
    _, keyboard = render_invite(settings, "elora_bot", 7, "Ali")
    button = keyboard[0][0]
    link = invite_link("elora_bot", 7)
    self.assertEqual(
        parse_qs(urlparse(button["url"]).query), {"url": [f"a {link} b"]}
    )
    CampaignButton(**button)
```

In `tests/test_referral_settings.py`:

```python
# in TestReferralSettings
def test_share_text_with_link_macro_must_fit_the_share_button(self):
    # 1935 letters fit here, 1932 without the macro: there is no "&text="
    ReferralSettings(**_valid_kwargs(share_text="{invite_link} " + "a" * 1935))
    with self.assertRaises(ValidationError):
        ReferralSettings(**_valid_kwargs(share_text="{invite_link} " + "a" * 1936))
    with self.assertRaises(ValidationError):
        ReferralSettings(
            **_valid_kwargs(share_text="{invite_link} " * 2 + "س" * 320)
        )

def test_share_text_macro_rejects_broken_placement(self):
    for text in (
        "join:{invite_link}now",
        "join{invite_link}",
        "{invite_link}را",
        "{invite_link}_",
        "  @elora_bot {invite_link}",
    ):
        with self.subTest(text=text):
            with self.assertRaises(ValidationError):
                ReferralSettings(**_valid_kwargs(share_text=text))

def test_share_text_macro_accepts_normal_placement(self):
    for text in ("{invite_link}", "join: {invite_link}.", "a\n{invite_link}\nb"):
        ReferralSettings(**_valid_kwargs(share_text=text))

def test_share_text_without_macro_may_start_with_at(self):
    ReferralSettings(**_valid_kwargs(share_text="@elora_bot join"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_campaign_invite tests.test_referral_settings`
Expected: FAIL in the new placement and macro tests; old tests pass.

- [ ] **Step 3: Implement in `src/referral/settings.py`**

`share_url` branches on `"{invite_link}" in share_text`. `_share_text_fits` keeps the length check (it already goes through `share_url`) and, only when the macro is present, also raises:

- `"put a space or new line around {invite_link}"` if `re.search(r"\w\{invite_link\}|\{invite_link\}[\w-]", text)`
- `"share text with {invite_link} cannot start with @"` if `text.lstrip().startswith("@")`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest discover -s tests -p "test_*.py"`
Expected: OK. Then `python -m black src tests`.

- [ ] **Step 5: Commit**

```bash
git add src/referral/settings.py tests/test_referral_settings.py tests/test_campaign_invite.py
git commit -m "feat(referral): place the invite link anywhere in the share text"
```

---

### Task 2: Panel validation, preview and help text

**Files:**
- Modify: `panel/src/pages/campaigns/invite/inviteFormat.js` (`sampleShareUrl`)
- Modify: `panel/src/pages/settings/add_edit/inviteFriendsLogic.js`
- Modify: `panel/src/pages/settings/add_edit/InviteFriends.js` (`share_text` schema, field and preview)
- Test: `panel/src/pages/campaigns/invite/inviteFormat.test.js`, `panel/src/pages/settings/add_edit/inviteFriendsLogic.test.js`

**Interfaces:**
- Consumes: the URL shapes and error rules from Task 1.
- Produces: `shareTextPlacementError(text: string): string | null` and `renderSharePreview(text: string, link: string): string`, both in `inviteFriendsLogic.js`. `sampleShareUrl` and `shareTextFits` keep their signatures. The campaign page already calls `sampleShareUrl`, so its preview and test send follow automatically.

- [ ] **Step 1: Write the failing tests**

`inviteFormat.test.js`:

```js
test('puts the link where the macro is and sends no text parameter', () => {
  const link = 'https://t.me/b?start=7';
  const params = new URL(sampleShareUrl(link, 'a {invite_link}\n& {invite_link}')).searchParams;
  expect(params.get('url')).toBe(`a ${link}\n& ${link}`);
  expect(params.has('text')).toBe(false);
});
```

`inviteFriendsLogic.test.js`:

```js
test('share text with the macro is measured without the text parameter', () => {
  expect(shareTextFits(`{invite_link} ${'a'.repeat(1935)}`)).toBe(true);
  expect(shareTextFits(`{invite_link} ${'a'.repeat(1936)}`)).toBe(false);
});

test('rejects broken macro placement', () => {
  ['join:{invite_link}now', 'join{invite_link}', '{invite_link}را', '  @elora {invite_link}'].forEach(
    (text) => expect(shareTextPlacementError(text)).toEqual(expect.any(String))
  );
  ['{invite_link}', 'join: {invite_link}.', '@elora join'].forEach((text) =>
    expect(shareTextPlacementError(text)).toBeNull()
  );
});

test('share preview shows where the link lands', () => {
  expect(renderSharePreview('a {invite_link} b {invite_link}', 'L')).toBe('a L b L');
  expect(renderSharePreview('{invite-link} {first_name}', 'L')).toBe('L\n{invite-link} {first_name}');
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run (in `panel/`): `yarn test --watchAll=false invite`
Expected: FAIL, the new functions are not exported and `text` is still sent.

- [ ] **Step 3: Implement the logic**

`sampleShareUrl` and `shareTextFits` branch on `text.includes('{invite_link}')` as in Task 1; `shareTextFits` keeps using the local `encode`. `shareTextPlacementError` returns `'Put a space or new line around {invite_link}.'`, `'With {invite_link}, the share text cannot start with @.'` or `null`; its glued-text check is `/[\p{L}\p{N}_]\{invite_link\}|\{invite_link\}[\p{L}\p{N}_-]/u`. `renderSharePreview` returns the replaced text, or `` `${link}\n${text}` `` without the macro.

- [ ] **Step 4: Wire `InviteFriends.js`**

- Add a yup `.test('placement', ...)` on `share_text` that reports `shareTextPlacementError` through `this.createError({ message })`.
- Set the field's helper text to: `Sent by your customer to friends. Use {invite_link} to choose where the link goes; without it the link comes first.`
- Under the field add a preview box like the invite message one, with `aria-label="Share text preview"`, caption `What the friend receives`, `dir="auto"`, showing `renderSharePreview(values.share_text ?? '', sampleInviteLink(botName))`.

- [ ] **Step 5: Run tests and build**

Run (in `panel/`): `yarn test --watchAll=false`, then `$env:CI='true'; yarn build`
Expected: all pass; build has no warnings.

- [ ] **Step 6: Check on real clients (needs a person)**

Save the share text `سلام\n{invite_link}\nbye & #1` (real line breaks). On Campaigns > Invite friends, send the test message, then tap its share button on Android, iOS and Telegram Desktop, and pick Saved Messages.
Expected on each: the draft shows the three lines in that order, the link is clickable, and nothing is added before `سلام`.

- [ ] **Step 7: Commit**

```bash
git add panel/src/pages/campaigns/invite panel/src/pages/settings/add_edit
git commit -m "feat(panel): position the invite link in the share text"
```
