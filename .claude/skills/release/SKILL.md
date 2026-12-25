---
name: release
description: Prepare a release (check main, propose the version, draft "Before you update") and push its tag after the owner agrees.
disable-model-invocation: true
argument-hint: "[vX.Y.Z or vX.Y.Z-rc.N] (default: propose one)"
---

Prepare a release. Version: "$ARGUMENTS" (empty means: propose one). How releases work: `docs/development.md`, "Releases".

Never approve a deployment, publish a draft, move `latest` or change GitHub settings. Those are the owner's.

1. `git fetch origin --tags`. Work with `origin/main`, not with the checked-out branch.
2. Its newest commit must have passed CI: `gh run list --workflow ci.yml --branch main --commit "$(git rev-parse origin/main)" --json status,conclusion,url`. If it failed or is still running, report that and stop.
3. Find the last public release: `gh release list --exclude-drafts --exclude-pre-releases --limit 1`. List what changed: `git log --no-merges --oneline <last>..origin/main`. Nothing new: stop.
4. Propose the version. Something new for operators or customers: raise the second number. Only fixes: raise the third. Check it: `gh api --paginate repos/NaderJafari/EloraVPNManager/releases --jq '.[] | select((.draft or .prerelease) | not) | .tag_name' | python scripts/check_release_tag.py <version>`.
5. Read what operators must know before they update:
   - `git diff --stat <last>..origin/main -- src/migration/alembic/versions .env.example src/config.py src/config_setting deploy Dockerfile docker`
   - Read each new migration in full. Say what it does to existing data, and whether it can be slow on large tables.
   - New or changed settings, with their default.
   - Changed behaviour that customers notice.
6. Write the tag message to a file outside the repository: the version on the first line, an empty line, then a short bullet list. This list becomes "Before you update". Plain words, for operators. Say so when there is no database change. The list of commits is added by the workflow.
7. Show the owner the version, the commit and the message. Then ask: may I push the tag `<version>`? Everyone can see the tag. Wait for a clear yes to exactly this version and commit.
8. Only the owner's account may push version tags. If `gh api repos/NaderJafari/EloraVPNManager --jq .permissions.admin` says `false`, push nothing: give the owner the two commands of this step with everything filled in, to run signed in as the owner. Otherwise: `git tag -a --cleanup=whitespace -F <file> <version> <commit>`, then `git push origin refs/tags/<version>`. Push nothing else.
9. Give the link of the run (`gh run list --workflow release.yml --limit 1 --json url`). Tell the owner that it waits for their approval when the checks are done, that they can edit the draft's notes before that, and that approving also updates their server when `DEPLOY_ENABLED` is `true`.

If a tag was wrong, do not move or reuse it. Make the next version.
