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
  rm -rf "$work" static elora-vpn-backend.zip
}
trap finish EXIT
if [ -e static ]; then
  echo "The folder static/ exists already, and this test would replace it." >&2
  exit 1
fi

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

port=$(docker port "$registry" 5000/tcp | head -n 1)
export IMAGE="localhost:${port##*:}/elora" TAG=v9.9.9 GITHUB_OUTPUT="$work/output"
for _ in $(seq 30); do
  curl -fs "http://localhost:${port##*:}/v2/" >/dev/null && break
  sleep 1
done

scripts/release.sh push-image
DIGEST=$(sed -n 's/^digest=//p' "$GITHUB_OUTPUT")
export DIGEST
echo "ok: pushed as $DIGEST"

if scripts/release.sh push-image >"$work/log" 2>&1; then fail "a version was built twice"; fi
grep -q 'exists already' "$work/log" || fail "unclear: $(cat "$work/log")"
echo "ok: a version is built once"

docker image rm --force "$IMAGE:$TAG" >/dev/null
scripts/release.sh test-image
echo "ok: the pushed image works"

scripts/release.sh move-latest
# what `elora install` and `elora update` compare
docker pull --quiet "$IMAGE:latest" >/dev/null
docker image inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$IMAGE:latest" | grep -qxF "$IMAGE@$DIGEST" ||
  fail "latest is another image"
echo "ok: latest is the same image"

scripts/release.sh zip
for file in static/index.html static/asset-manifest.json main.py .env.example alembic.ini requirements.txt \
  src/__init__.py src/migration/alembic/env.py pyqrcode/__init__.py; do
  unzip -l elora-vpn-backend.zip | awk '{print $4}' | grep -qxF "$file" || fail "$file is not in the zip"
done
echo "ok: the zip for install.sh"

echo "All checks passed."
