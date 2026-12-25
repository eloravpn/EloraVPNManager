#!/usr/bin/env bash
# Tests the parts of scripts/release.sh that talk to GitHub and to the server, with
# stand-ins for `gh` and `ssh`. Needs no Docker. Usage: scripts/tests/release_test.sh
# shellcheck disable=SC2016 # shell code that must stay text
set -euo pipefail

scripts=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export WORK=$work GITHUB_REPOSITORY=owner/repo
export GITHUB_OUTPUT="$work/output"
export GIT_CONFIG_GLOBAL="$work/gitconfig" GIT_CONFIG_NOSYSTEM=1
git config --global user.name test
git config --global user.email test@example.com
git config --global init.defaultBranch main
git config --global core.autocrlf false

mkdir "$work/bin"
cat >"$work/bin/gh" <<'STUB'
#!/usr/bin/env bash
echo "gh $*" >>"$WORK/calls"
case "$*" in
  *releases*) [ ! -e "$WORK/api-down" ] && cat "$WORK/published" ;;
  *environments/production*) [ -e "$WORK/reviewers" ] && cat "$WORK/reviewers" ;;
  *"--json isDraft"*)
    [ ! -e "$WORK/api-down" ] || { echo 'error connecting to api.github.com' >&2 && exit 1; }
    [ -e "$WORK/draft" ] || { echo 'release not found' >&2 && exit 1; }
    cat "$WORK/draft"
    ;;
  *"--json assets"*) cat "$WORK/assets" ;;
esac
STUB
cat >"$work/bin/ssh" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$@" >"$WORK/ssh-arguments"
while [ $# -gt 0 ]; do
  case $1 in
    -E) echo 'Connection closed by 203.0.113.9 port 22, 2001:db8::9' >"$2" ;;
    -i) cp "$2" "$WORK/ssh-key" ;;
  esac
  shift
done
echo 'Downloading...'
echo 'sudo: unable to resolve host vpn-server-7: Name or service not known' >&2
echo 'Error: 198.51.100.4 did not answer.' >&2
exit "$(cat "$WORK/ssh-code")"
STUB
cat >"$work/bin/docker" <<'STUB'
#!/usr/bin/env bash
echo "docker $*" >>"$WORK/calls"
[[ $* != *inspect* ]] || cat "$WORK/latest"
STUB
chmod +x "$work"/bin/*
# on Windows, python3 can be a link to the shop
if ! python3 -c '' 2>/dev/null; then
  printf '#!/usr/bin/env bash\nexec python "$@"\n' >"$work/bin/python3"
  chmod +x "$work/bin/python3"
fi
export PATH="$work/bin:$PATH"

run() { # expected exit code: 0 or 1, text the output must contain, step
  local code=0
  : >"$work/calls"
  : >"$GITHUB_OUTPUT"
  bash "$scripts/release.sh" "$3" >"$work/log" 2>&1 || code=$?
  if [ "$code" -ne "$1" ] || ! grep -qF -- "$2" "$work/log" "$work/calls" "$GITHUB_OUTPUT"; then
    echo "FAIL: $name: exit code $code, expected $1 and '$2'" >&2
    cat "$work/log" "$work/calls" >&2
    exit 1
  fi
  echo "ok: $name"
}

not_called() { # text
  if grep -qF -- "$1" "$work/calls"; then
    echo "FAIL: $name: called '$1'" >&2
    exit 1
  fi
}

# --- a repository with the tag, the way actions/checkout leaves it
git init -q --bare "$work/origin"
git clone -q "$work/origin" "$work/repo" 2>/dev/null
cd "$work/repo"
mkdir scripts
cp "$scripts"/*.py scripts/
git add .
git commit -q -m 'feat: first'
git tag v1.0.0
git commit -q --allow-empty -m 'fix: $(touch hacked) `touch hacked`'
printf 'Release\n\n- Back up first.\n' | git tag -a v1.1.0 -F -
git tag v1.1.0-rc.1
git push -q origin main --tags
git checkout -q -b side
git commit -q --allow-empty -m 'fix: never merged'
git tag v1.2.0
git push -q origin v1.2.0
git checkout -q main
git tag -f v1.1.0 'v1.1.0^{commit}' >/dev/null
export GITHUB_SHA
GITHUB_SHA=$(git rev-parse HEAD)
echo v1.0.0 >"$work/published"
echo 1 >"$work/reviewers"

# --- verify
export TAG=v1.1.0
name="verify accepts a tag on main"
run 0 previous=v1.0.0 verify
name="verify accepts a pre-release"
TAG=v1.1.0-rc.1 run 0 previous=v1.0.0 verify
name="verify refuses a commit outside main"
TAG=v1.2.0 GITHUB_SHA=$(git rev-parse side) run 1 'v1.2.0 is not on main' verify
name="verify refuses a moved tag"
GITHUB_SHA=$(git rev-parse side) run 1 'was moved' verify
name="verify refuses a badly named tag"
TAG='v1.1.0$(touch hacked)' run 1 'is not a release tag' verify
echo v1.1.0 >"$work/published"
name="verify refuses a version that is not newer"
run 1 'is not newer' verify
echo v1.0.0 >"$work/published"
touch "$work/api-down"
name="verify stops when GitHub does not answer"
run 1 releases verify
rm "$work/api-down"
echo 0 >"$work/reviewers"
name="verify refuses an environment without reviewers"
run 1 'no required reviewer' verify
rm "$work/reviewers"
name="verify refuses a missing environment"
run 1 'no required reviewer' verify

# --- draft
export PREVIOUS=v1.0.0
name="draft uses the tag's message and the commits as text"
run 0 'gh release create v1.1.0 elora-vpn-backend.zip --draft --verify-tag' draft
not_called --prerelease
grep -qF -- '- Back up first.' notes.md
grep -qF '$(touch hacked) `touch hacked`' notes.md
[ ! -e hacked ]
name="draft marks a pre-release"
TAG=v1.1.0-rc.1 run 0 --prerelease draft
echo true >"$work/draft"
name="draft stops when GitHub does not answer"
touch "$work/api-down"
run 1 'error connecting' draft
not_called 'release create'
rm "$work/api-down"
name="a second run keeps the notes of the draft"
run 0 'gh release upload v1.1.0 elora-vpn-backend.zip' draft
not_called 'release create'
not_called 'release edit'
echo false >"$work/draft"
name="draft does not touch a public release"
run 1 'public already' draft
not_called 'release upload'

# --- deploy
digest=sha256:$(printf 'a%.0s' $(seq 64))
export DIGEST=$digest DEPLOY_ENABLED=true DEPLOY_HOST=ssh://server.example.com:2222 DEPLOY_USER=elora-deploy
export DEPLOY_KEY=$'-----BEGIN\nkey\n-----END' DEPLOY_KNOWN_HOSTS='[server.example.com]:2222 ssh-ed25519 AAAA'
echo 0 >"$work/ssh-code"
name="deploy asks for this version and image"
run 0 'The server runs v1.1.0' deploy
[ "$(tail -n 1 "$work/ssh-arguments")" = "deploy v1.1.0 $digest" ]
grep -qx 'StrictHostKeyChecking=yes' "$work/ssh-arguments"
[ "$(cat "$work/ssh-key")" = "$DEPLOY_KEY" ]
[ "$(tail -c 1 "$work/ssh-key" | od -An -c | tr -d ' ')" = '\n' ]
name="deploy hides addresses"
run 0 'closed by <address> port 22, <address>' deploy
name="deploy hides addresses in what the server prints"
run 0 'Error: <address> did not answer.' deploy
if grep -E '203\.0\.113|198\.51\.100|2001:db8|vpn-server-7' "$work/log"; then exit 1; fi
name="deploy hides the server's name"
run 0 '::add-mask::server.example.com' deploy
for expected in '10:nothing changed' '20:old version is running again' '30:DECIDE NOW' \
  '255:result is unknown' '1:result is unknown' '64:result is unknown'; do
  echo "${expected%%:*}" >"$work/ssh-code"
  name="deploy explains exit code ${expected%%:*}"
  run 1 "${expected#*:}" deploy
done
rm "$work/ssh-arguments"
name="deploy is off by default"
DEPLOY_ENABLED='' run 0 'no server is updated' deploy
name="deploy never sends a pre-release"
TAG=v1.1.0-rc.1 run 0 'never deployed' deploy
name="deploy needs its secrets"
DEPLOY_KNOWN_HOSTS='' run 1 'no secret DEPLOY_KNOWN_HOSTS' deploy
[ ! -e "$work/ssh-arguments" ]

# --- publish
echo elora-vpn-backend.zip >"$work/assets"
echo "$digest" >"$work/latest"
name="publish moves latest, then makes the release public"
run 0 'gh release edit v1.1.0 --verify-tag --draft=false --prerelease=false --latest' publish
[ "$(grep -nm1 'imagetools create' "$work/calls" | cut -d: -f1)" -lt "$(grep -nm1 'release edit' "$work/calls" | cut -d: -f1)" ]
name="publish does not move latest for a pre-release"
TAG=v1.1.0-rc.1 run 0 '--draft=false --prerelease --latest=false' publish
not_called imagetools
echo "${digest/aa/00}" >"$work/latest"
name="publish stops when latest is another image"
run 1 'latest is' publish
not_called 'release edit'
echo "$digest" >"$work/latest"
echo v1.3.0 >"$work/published"
name="publish refuses when a newer version is public"
run 1 'is not newer' publish
not_called imagetools
echo v1.0.0 >"$work/published"
echo 'elora-vpn-backend.zip notes.pdf' >"$work/assets"
name="publish refuses other files, because install.sh takes the first"
run 1 'must have only' publish
not_called imagetools

echo "All checks passed."
