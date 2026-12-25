#!/usr/bin/env bash
# The steps of .github/workflows/release.yml. Tests: scripts/tests/release_test.sh and
# scripts/tests/release_image_test.sh
#
# Usage: TAG=vX.Y.Z scripts/release.sh <step>, with the other variables a step reads.
# shellcheck disable=SC2153 # DIGEST and PREVIOUS come from the workflow
set -euo pipefail
shopt -s inherit_errexit # a failure inside $(...) counts too

image=${IMAGE:-ghcr.io/naderjafari/eloravpnmanager}
zip_name=elora-vpn-backend.zip

fail() {
  echo "::error::$*" >&2
  exit 1
}

output() { # name, value
  echo "$1=$2" >>"${GITHUB_OUTPUT:-/dev/stdout}"
}

# actions/checkout replaces an annotated tag with a plain one, which loses its message.
fetch_tag() {
  local commit
  git fetch --quiet --force origin "refs/tags/$TAG:refs/tags/$TAG"
  commit=$(git rev-parse "refs/tags/$TAG^{commit}")
  [ "$commit" = "$(git rev-parse "$GITHUB_SHA^{commit}")" ] || fail "$TAG was moved to another commit."
}

# Prints the newest public release before this one. Fails if this one is not newer.
previous_release() {
  local published
  # on its own line, because an unanswered question must not look like "no releases"
  published=$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases" \
    --jq '.[] | select((.draft or .prerelease) | not) | .tag_name')
  python3 scripts/check_release_tag.py "$TAG" <<<"$published"
}

is_prerelease() { [[ $TAG == *-* ]]; }

step_verify() {
  local previous reviewers
  previous=$(previous_release)
  fetch_tag
  git fetch --quiet origin main
  git merge-base --is-ancestor "refs/tags/$TAG" FETCH_HEAD || fail "$TAG is not on main."
  # GitHub creates a missing environment by itself, without reviewers
  reviewers=$(gh api "repos/$GITHUB_REPOSITORY/environments/production" \
    --jq '[.protection_rules[] | select(.type == "required_reviewers") | .reviewers[]] | length') || reviewers=0
  [ "$reviewers" -gt 0 ] ||
    fail "The environment 'production' has no required reviewer, so nobody would approve this release."
  output previous "$previous"
}

step_push_image() {
  local found digest commit
  if found=$(docker buildx imagetools inspect "$image:$TAG" 2>&1); then
    # An earlier try of this release pushed it. A second build would be another image,
    # while this one may already run on a server.
    digest=$(remote_digest "$TAG")
    docker pull --quiet "$image@$digest"
    commit=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image@$digest")
    [ "$commit" = "$GITHUB_SHA" ] || fail "$image:$TAG exists already, from another commit. Make the next version."
    output digest "$digest"
    return
  fi
  # "denied" is the answer for a package that does not exist yet. If it means something
  # else, the push fails too.
  grep -qiE 'not found|denied|forbidden' <<<"$found" || fail "The registry did not answer: $found"
  docker build --tag "$image:$TAG" --build-arg VERSION="$TAG" \
    --label "org.opencontainers.image.revision=$GITHUB_SHA" \
    --build-arg BUILD_DATE="$(date -u '+%Y-%m-%d %H:%M:%S UTC')" .
  docker push "$image:$TAG"
  digest=$(remote_digest "$TAG")
  output digest "$digest"
}

remote_digest() { # tag
  local digest
  digest=$(docker buildx imagetools inspect "$image:$1" --format '{{.Manifest.Digest}}')
  [[ $digest =~ ^sha256:[0-9a-f]{64}$ ]] || fail "$image:$1 has no digest: $digest"
  echo "$digest"
}

step_test_image() {
  local version
  docker pull --quiet "$image@$DIGEST"
  version=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$image@$DIGEST")
  [ "$version" = "$TAG" ] || fail "The image is $version, not $TAG."
  deploy/tests/smoke.sh "$image@$DIGEST"
}

# For servers without Docker: install.sh downloads the first file of the latest release.
step_zip() {
  local container
  # the panel from the tested image, not a second build
  container=$(docker create "$image@$DIGEST")
  rm -rf static "$zip_name"
  docker cp --quiet "$container:/app/static" static
  docker rm "$container" >/dev/null
  zip -qr "$zip_name" static/ pyqrcode/ main.py .env.example alembic.ini requirements.txt src/
}

step_draft() {
  local draft options=()
  fetch_tag
  if draft=$(gh release view "$TAG" --json isDraft --jq .isDraft 2>&1); then
    [ "$draft" = true ] || fail "$TAG is public already."
    # its notes may have been edited
    gh release upload "$TAG" "$zip_name" --clobber
    return
  fi
  [ "$draft" = "release not found" ] || fail "GitHub did not answer: $draft"
  python3 scripts/release_notes.py "$TAG" --since "$PREVIOUS" >notes.md
  if is_prerelease; then options=(--prerelease); fi
  gh release create "$TAG" "$zip_name" --draft --verify-tag --title "Release Version ${TAG#v}" \
    --notes-file notes.md "${options[@]}"
}

# Everybody can read these logs.
without_addresses() {
  sed -uE 's/(unable to resolve host) .*/\1/; s/[0-9]{1,3}(\.[0-9]{1,3}){3}/<address>/g; s/[0-9A-Fa-f]*:[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*/<address>/g'
}

step_deploy() {
  local work code=0 host name
  if is_prerelease; then
    echo "A pre-release is never deployed."
    return
  fi
  if [ "${DEPLOY_ENABLED:-}" != true ]; then
    echo "DEPLOY_ENABLED is not 'true', so no server is updated."
    return
  fi
  for name in DEPLOY_HOST DEPLOY_USER DEPLOY_KEY DEPLOY_KNOWN_HOSTS; do
    [ -n "${!name:-}" ] || fail "The environment 'production' has no secret $name."
  done
  [[ $DIGEST =~ ^sha256:[0-9a-f]{64}$ ]] || fail "'$DIGEST' is not a digest."

  # DEPLOY_HOST can be ssh://host:port, and GitHub hides only the whole value
  host=${DEPLOY_HOST#ssh://}
  echo "::add-mask::${host%:*}"
  work=$(mktemp -d)
  : >"$work/log"
  # shellcheck disable=SC2064 # the folder of now
  trap "rm -rf '$work'" EXIT
  (
    umask 077
    printf '%s\n' "$DEPLOY_KEY" >"$work/key"
    printf '%s\n' "$DEPLOY_KNOWN_HOSTS" >"$work/known_hosts"
  )
  ssh -T -E "$work/log" -i "$work/key" -l "$DEPLOY_USER" \
    -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=30 -o LogLevel=ERROR \
    -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$work/known_hosts" -o GlobalKnownHostsFile=/dev/null \
    -o ServerAliveInterval=15 -o ServerAliveCountMax=8 \
    "$DEPLOY_HOST" "deploy $TAG $DIGEST" </dev/null 2>&1 | without_addresses || code=${PIPESTATUS[0]}
  without_addresses <"$work/log"

  case $code in
    0) echo "The server runs $TAG." ;;
    10) fail "Exit code 10: the server refused the update and nothing changed. The reason is above. Solve it, then use 'Re-run failed jobs'." ;;
    20) fail "Exit code 20: $TAG did not work, and the old version is running again with the same data. Why: /opt/elora/last-run.log on the server. Fix it in a new version." ;;
    30) fail "Exit code 30: DECIDE NOW. The server may be offline, or customers may be using a version that does not work properly. The commands to go back are above. On the server: sudo elora status" ;;
    *) fail "Exit code $code: the result is unknown, because the connection or the key failed. An update that started goes on without the connection. On the server: sudo elora status. After that, 'Re-run failed jobs' is safe." ;;
  esac
}

step_publish() {
  local files
  fetch_tag
  # a newer version can be public by now, and `latest` must not go back
  previous_release >/dev/null
  files=$(gh release view "$TAG" --json assets --jq '[.assets[].name] | join(" ")')
  [ "$files" = "$zip_name" ] || fail "The draft must have only the file $zip_name, but has: $files"
  if is_prerelease; then
    gh release edit "$TAG" --verify-tag --draft=false --prerelease --latest=false
    return
  fi
  # first, because the check above refuses a second run once the release is public
  step_move_latest
  gh release edit "$TAG" --verify-tag --draft=false --prerelease=false --latest
}

# The same image under another name. Another digest would look like another version.
step_move_latest() {
  local digest
  docker buildx imagetools create --prefer-index=false --tag "$image:latest" "$image@$DIGEST"
  digest=$(remote_digest latest)
  [ "$digest" = "$DIGEST" ] || fail "latest is $digest, not $DIGEST."
}

case ${1:-} in
  verify | push-image | test-image | zip | draft | deploy | publish | move-latest) "step_${1//-/_}" ;;
  *) fail "Unknown step '${1:-}'." ;;
esac
