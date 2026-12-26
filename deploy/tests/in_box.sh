#!/usr/bin/env bash
# Runs a test on a machine of its own: a container with systemd, Docker and PostgreSQL.
# Usage: deploy/tests/in_box.sh <image> <test>, for example server_test.sh
# GitHub's machines sometimes have a proxy of their own on 127.0.0.2:443, and then nothing
# can use port 443 of every address (actions/runner-images#15496). The box has its own ports.
set -euo pipefail

image=${1:?usage: in_box.sh <image> <test>}
test=${2:?usage: in_box.sh <image> <test>}
root=$(cd "$(dirname "$0")/../.." && pwd)
box="elora-box-$$"
finish() {
  code=$?
  trap - EXIT
  [ "$code" -eq 0 ] || docker exec "$box" journalctl -u docker -n 40 --no-pager || true
  docker rm --force --volumes "$box" >/dev/null 2>&1 || true
  exit "$code"
}
trap finish EXIT

# Ubuntu 22.04 has a Python that v1.27.3 runs on, for migrate_test.sh
docker build --quiet --tag elora-box - <<'DOCKERFILE'
FROM ubuntu:22.04
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  systemd systemd-sysv dbus docker.io docker-buildx docker-compose-v2 postgresql python3-venv \
  gcc libpq-dev python3-dev libnss-myhostname curl ca-certificates iproute2 openssl procps unzip >/dev/null
CMD ["/sbin/init"]
DOCKERFILE
docker run --detach --privileged --cgroupns private --name "$box" --tmpfs /run --tmpfs /run/lock \
  --volume /var/lib/docker --volume /var/lib/containerd --volume "$root:/repo:ro" elora-box >/dev/null
# Docker mounts /etc/hosts, and `sed -i` cannot replace a mounted file
docker exec "$box" sh -c 'cp /etc/hosts /tmp/hosts && umount /etc/hosts && cp /tmp/hosts /etc/hosts'
for _ in $(seq 60); do
  docker exec "$box" docker info >/dev/null 2>&1 && break
  sleep 1
done
docker save "$image" | docker exec --interactive "$box" docker load --quiet
docker exec "$box" "/repo/deploy/tests/$test" "$image"
