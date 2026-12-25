#!/usr/bin/env bash
# Rehearses the image steps of scripts/release.sh with a registry on this computer.
# Usage: scripts/tests/release_image_test.sh
set -euo pipefail

cd "$(dirname "$0")/../.."
work=$(mktemp -d)
registry=$(docker run --rm -d -p 127.0.0.1::5000 \
  registry:3.0.0@sha256:6c5666b861f3505b116bb9aa9b25175e71210414bd010d92035ff64018f9457e)
finish() {
  docker stop "$registry" >/dev/null
  rm -rf "$work"
}
trap finish EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

port=$(docker port "$registry" 5000/tcp | head -n 1)
export IMAGE="localhost:${port##*:}/elora" TAG=v9.9.9 GITHUB_OUTPUT="$work/output"
export GITHUB_SHA=1111111111111111111111111111111111111111
for _ in $(seq 30); do
  curl -fs "http://localhost:${port##*:}/v2/" >/dev/null && break
  sleep 1
done

scripts/release.sh push-image
DIGEST=$(sed -n 's/^digest=//p' "$GITHUB_OUTPUT")
export DIGEST
echo "ok: pushed as $DIGEST"

# as after "Re-run all jobs", or a run that stopped after the push
: >"$GITHUB_OUTPUT"
scripts/release.sh push-image
[ "$(cat "$GITHUB_OUTPUT")" = "digest=$DIGEST" ] || fail "a second run gives another image"
echo "ok: a second run uses the same image"

if GITHUB_SHA=2222222222222222222222222222222222222222 scripts/release.sh push-image >"$work/log" 2>&1; then
  fail "the image of another commit was accepted"
fi
grep -q 'another commit' "$work/log" || fail "unclear: $(cat "$work/log")"
echo "ok: a version never changes"

docker image rm --force "$IMAGE:$TAG" >/dev/null
scripts/release.sh test-image
echo "ok: the pushed image works"

scripts/release.sh move-latest
# what `elora install` and `elora update` compare
docker pull --quiet "$IMAGE:latest" >/dev/null
docker image inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$IMAGE:latest" >"$work/digests"
grep -qxF "$IMAGE@$DIGEST" "$work/digests" || fail "latest is another image"
echo "ok: latest is the same image"

echo "All checks passed."
