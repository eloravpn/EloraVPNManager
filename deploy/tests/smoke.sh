#!/usr/bin/env bash
# Starts the whole stack from an image, the way a server does, and checks it.
# Usage: deploy/tests/smoke.sh <image>
# Bots and scheduled jobs are off. Everything it creates is removed at the end.
set -euo pipefail

image=${1:?usage: smoke.sh <image>}
work=$(mktemp -d)
project="elora-smoke-$$"
read -r port tls_port < <(python3 - <<'EOF'
import socket

sockets = [socket.socket() for _ in range(2)]
for s in sockets:
    s.bind(("", 0))
print(*(s.getsockname()[1] for s in sockets))
EOF
)
url="http://localhost:$port"

compose() {
  docker compose --project-directory "$work" --project-name "$project" \
    --env-file "$work/compose.env" \
    -f "$work/compose.yaml" -f "$work/compose.port.yaml" -f "$work/check.yaml" "$@"
}

finish() {
  code=$?
  trap - EXIT
  if [ "$code" -ne 0 ]; then
    echo "--- FAILED, last log lines:"
    compose logs --tail 60 || true
  fi
  compose down --volumes --remove-orphans --timeout 5 >/dev/null 2>&1 || true
  rm -rf "$work"
  exit "$code"
}
trap finish EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

same() { # name, actual, expected
  [ "$2" = "$3" ] || fail "$1: got '$2', expected '$3'"
  echo "ok: $1"
}

wait_healthy() {
  for _ in $(seq 60); do
    if [ "$(curl -s --max-time 5 "$url/api/health")" = '{"status":"ok"}' ]; then
      return
    fi
    sleep 1
  done
  fail "$1: not healthy after 60 tries"
}

# --- the server files come out of the image, as on a real server
docker run --rm --user "$(id -u)" -v "$work:/out" "$image" server-files
for file in compose.yaml compose.https.yaml compose.port.yaml Caddyfile; do
  [ -f "$work/$file" ] || fail "server-files did not copy $file"
done

cat >"$work/compose.env" <<EOF
ELORA_IMAGE=$image
ELORA_VERSION=smoke
ELORA_SITES=http://:$port, https://localhost:$tls_port
ELORA_PORT=$port
ELORA_TZ=Asia/Tehran
POSTGRES_PASSWORD=smoke
EOF

cat >"$work/check.yaml" <<EOF
services:
  caddy:
    ports: ["$tls_port:$tls_port"]
  elora:
    environment:
      ELORA_CHECK_MODE: "1"
EOF

# Hard values on purpose: quotes, spaces, `$`, several lines, a database address
# that must lose, and settings that would make Elora unreachable.
cat >"$work/.env" <<'EOF'
SUDO_USERNAME = "admin"
SUDO_PASSWORD = "p$a'ss word"
AVAILABLE_SERVICES="
1:basic:20:60:https://pay.example.com/1,
1:pro:80:190:https://pay.example.com/2,
"
DEBUG = True
UVICORN_HOST = "127.0.0.1"
UVICORN_PORT = 9999
UVICORN_UDS = "/tmp/elora.sock"
TELEGRAM_API_TOKEN = "1:fake"
SQLALCHEMY_DATABASE_URL = "postgresql://nobody:wrong@localhost/none"
EOF

# --- the image itself
docker run --rm --entrypoint sh "$image" -c 'test ! -e /app/.env' || fail "the image contains /app/.env"
# CI puts these two files next to the server files before it builds
docker run --rm --entrypoint sh "$image" -c \
  'test ! -e server-files/.env && test ! -e server-files/compose.env' ||
  fail "the image contains a server's private settings"
echo "ok: no private settings in the image"

# --- first start
compose run --rm elora migrate
compose up -d --wait --wait-timeout 90
wait_healthy "first start"
echo "ok: healthy"

version=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$image")
[ -n "$version" ] || fail "the image has no version label"
field() { python3 -c 'import json, sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }
same "version" "$(curl -fsS "$url/api/version" | field version)" "$version"
same "managed by Docker" "$(curl -fsS "$url/api/version" | field managed_by_docker)" True

page=$(curl -fsS "$url/")
grep -q '<div id="root">' <<<"$page" || fail "/ is not the panel"
script=$(curl -fsS "$url/static/asset-manifest.json" | python3 -c 'import json, sys; print(json.load(sys.stdin)["files"]["main.js"])')
curl -fsS "$url$script" -o /dev/null || fail "panel file $script does not load"
echo "ok: the panel loads"
same "API address" "$(curl -fsS "$url/static/config.json" | field BASE_URL)" "$url/api/"
# Caddy signs a certificate for localhost by itself
same "API address over HTTPS" \
  "$(curl -fsSk --retry 10 --retry-delay 1 --retry-all-errors "https://localhost:$tls_port/static/config.json" | field BASE_URL)" \
  "https://localhost:$tls_port/api/"

elora=$(compose ps -q elora)
postgres=$(compose ps -q postgres)
same "ports published by elora" "$(docker port "$elora")" ""
same "ports published by postgres" "$(docker port "$postgres")" ""
same "user" "$(compose exec -T elora stat -c %u /proc/1)" 10001
same "time zone" "$(compose exec -T elora date +%z)" +0330
same "database time zone" "$(compose exec -T postgres psql -U elora -d elora_db -Atc 'show timezone')" Asia/Tehran

# the app's own settings module reads the mounted file
compose exec -T elora python - <<'EOF' || fail ".env values changed on the way in"
from src import config

assert config.SUDOERS == {"admin": "p$a'ss word"}, "SUDO_PASSWORD"
assert config.AVAILABLE_SERVICES == [
    "\n1:basic:20:60:https://pay.example.com/1",
    "\n1:pro:80:190:https://pay.example.com/2",
    "\n",
], config.AVAILABLE_SERVICES
EOF
echo "ok: .env values"
# the first start made an owner of that login
same "log in" "$(curl -s -o /dev/null -w '%{http_code}' -d username=admin --data-urlencode "password=p\$a'ss word" "$url/api/admin/token")" 200

# running sync jobs get as long to finish as systemd gave them
same "seconds to stop" "$(docker inspect -f '{{.Config.StopTimeout}}' "$elora")" 90

# --- the panel's restart button sends SIGTERM to the app
compose exec -T elora python -c 'import os, signal; os.kill(1, signal.SIGTERM)'
for _ in $(seq 30); do
  [ "$(docker inspect -f '{{.RestartCount}}' "$elora")" -gt 0 ] && break
  sleep 1
done
same "restarts after SIGTERM" "$(docker inspect -f '{{.RestartCount}}' "$elora")" 1
wait_healthy "restart button"

# --- after a server reboot Elora can be up before the database
docker stop "$elora" "$postgres" >/dev/null
docker start "$elora" >/dev/null
sleep 3
SECONDS=0
docker stop --time 30 "$elora" >/dev/null
[ "$SECONDS" -lt 15 ] || fail "Elora ignores a stop while it waits for the database"
echo "ok: stops while it waits for the database"
docker start "$elora" >/dev/null
sleep 3
docker start "$postgres" >/dev/null
wait_healthy "reboot"
echo "ok: healthy after a reboot"

# --- no database: a clear error, not a hang
compose stop --timeout 5 elora postgres
if output=$(compose run --rm --no-deps -e DB_WAIT_SECONDS=3 elora serve 2>&1); then
  fail "started without a database"
fi
grep -q 'Database postgres:5432/elora_db did not answer' <<<"$output" || fail "unclear error: $output"
if grep -q 'smoke@' <<<"$output"; then
  fail "the error shows the database password"
fi
echo "ok: a missing database is named"

echo "All checks passed."
