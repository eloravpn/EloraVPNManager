#!/usr/bin/env bash
# Runs the commands of docs/deployment/install.md on a clean Debian, in a container
# with a Docker of its own. Usage: deploy/tests/install_guide_test.sh <image>
# The given image takes the place of the public one.
set -euo pipefail

image=${1:?usage: install_guide_test.sh <image>}
public=ghcr.io/naderjafari/eloravpnmanager:latest
guide=$(cd "$(dirname "$0")/../.." && pwd)/docs/deployment/install.md
work=$(mktemp -d)
box="elora-guide-$$"
finish() {
  code=$?
  trap - EXIT
  [ "$code" -eq 0 ] || docker exec "$box" tail -n 40 /var/log/dockerd.log || true
  docker rm --force --volumes "$box" >/dev/null 2>&1 || true
  rm -rf "$work"
  exit "$code"
}
trap finish EXIT

# the commands of the guide, up to its marker
sed '/^<!-- deploy\/tests\/install_guide_test.sh/q' "$guide" | tr -d '\r' |
  awk '/^```/ { inside = ($0 == "```bash"); next } inside' >"$work/commands"
grep -q 'get.docker.com' "$work/commands"
grep -q 'server-files' "$work/commands"
grep -q 'elora install' "$work/commands"
sed '/get\.docker\.com/!d' "$work/commands" >"$work/1-docker.sh"
sed '/get\.docker\.com/d' "$work/commands" >"$work/2-elora.sh"
# `install` normally asks the registry, which does not have this image
sed -i "s|elora install .*|& --image $public|" "$work/2-elora.sh"

docker tag "$image" "$public"
docker run --detach --privileged --name "$box" --volume /var/lib/docker --volume "$work:/work:ro" \
  debian:12 sleep infinity >/dev/null
inside() { docker exec "$box" "$@"; }
inside sh -c 'apt-get update -qq && apt-get install -y -qq sudo curl ca-certificates' >/dev/null

echo "--- 1. Install Docker"
inside bash -euo pipefail -x /work/1-docker.sh >"$work/docker.log" 2>&1 || {
  tail -n 40 "$work/docker.log"
  exit 1
}
# there is no systemd here to start it
docker exec --detach "$box" sh -c 'dockerd >/var/log/dockerd.log 2>&1'
for _ in $(seq 60); do
  inside docker info >/dev/null 2>&1 && break
  sleep 1
done
docker save "$public" | docker exec --interactive "$box" docker load --quiet

echo "--- 2. Install Elora"
inside bash -euo pipefail -x /work/2-elora.sh
inside elora status
# Caddy redirects to HTTPS. The domain does not point here, so there is no certificate.
[ "$(inside curl -s -o /dev/null -w '%{http_code}' -H 'Host: panel.example.com' http://localhost/)" = 308 ]
inside elora backup

echo "All checks passed."
