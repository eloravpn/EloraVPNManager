#!/usr/bin/env bash
# Updates Elora with the server command, to good and to broken releases.
# Usage, as root on a throwaway Linux machine with systemd: deploy/tests/update_test.sh <image>
# It has its own folder, Docker project, registry and images, and removes them at the
# end. Bots and jobs are on, with no tokens and only a test user.
set -euo pipefail

image=${1:?usage: update_test.sh <image>}
[ "$(id -u)" -eq 0 ] || { echo "run it as root" >&2; exit 1; }

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
export ELORA_HOME="$work/elora"
export COMPOSE_PROJECT_NAME="elora-update-test-$$"
export ELORA_WAIT_SECONDS=60
elora="$ELORA_HOME/elora"
read -r port registry_port < <(python3 - <<'PY'
import socket

sockets = [socket.socket() for _ in range(2)]
for s in sockets:
    s.bind(("", 0))
print(*(s.getsockname()[1] for s in sockets))
PY
)
url="http://localhost:$port"
releases="localhost:$registry_port/elora"
registry="$COMPOSE_PROJECT_NAME-registry"

in_project() { docker "$1" ls -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME" "${@:2}"; }

finish() {
  code=$?
  trap - EXIT
  if [ "$code" -ne 0 ]; then
    echo "--- FAILED, last output and log lines:"
    tail -n 40 "$work/output" "$ELORA_HOME/last-run.log" "$ELORA_HOME/update.state" 2>/dev/null || true
    for container in $(in_project container --all); do
      docker logs --tail 40 "$container" 2>&1 || true
    done
  fi
  in_project container --all | xargs -r docker rm --force --volumes >/dev/null || true
  in_project volume | xargs -r docker volume rm >/dev/null || true
  in_project network | xargs -r docker network rm >/dev/null || true
  docker rm --force --volumes "$registry" >/dev/null 2>&1 || true
  docker images -q "$releases" | sort -u | xargs -r docker rmi --force >/dev/null 2>&1 || true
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

container() { docker ps -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME" --filter "label=com.docker.compose.service=$1"; }
sql() { docker exec -i "$(container postgres)" psql -U elora -d elora_db -Atqc "$1"; }
version() { curl -s --max-time 10 --retry 5 --retry-delay 1 --retry-all-errors "$url/api/version" | python3 -c 'import json, sys; print(json.load(sys.stdin)["version"])'; }
started() { docker inspect -f '{{.State.StartedAt}}' "$(container elora)"; }

update() { # name, expected exit code, arguments...
  local code=0
  timeout 600 "$elora" update "${@:3}" >"$work/output" 2>&1 || code=$?
  same "$1: exit code" "$code" "$2"
}

says() { grep -qF -- "$1" "$work/output" || fail "the output does not say '$1'"; }

unchanged() { # name, version
  same "$1: version" "$(version)" "$2"
  same "$1: migration" "$(sql 'SELECT version_num FROM alembic_version')" "$revision"
  same "$1: balance" "$(sql "SELECT balance FROM \"user\" WHERE username = 'kept'")" 12345
  [ ! -e "$ELORA_HOME/update.state" ] || fail "$1: update.state was left behind"
}

refused() { # name, message, arguments...
  update "$1" 10 "${@:3}"
  says "$2"
  same "$1: Elora kept running" "$(started)" "$running_since"
}

# --- releases
docker run -d --name "$registry" -p "127.0.0.1:$registry_port:5000" \
  registry:3@sha256:b16f50434f3fc0f545c4b340b166b0d80f229c027859729bff1407396d006586 >/dev/null
curl -s --retry 20 --retry-delay 1 --retry-all-errors "http://localhost:$registry_port/v2/" >/dev/null

release() { # version, kind, base
  docker build -q --build-arg "BASE=${3:-$image}" --build-arg "VERSION=$1" --build-arg "KIND=$2" \
    -t "$releases:$1" "$here/fixtures" >/dev/null
  docker push -q "$releases:$1" >/dev/null
}
digest() { docker image inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' "$releases:$1" | sed -n "s|^$releases@||p" | head -n 1; }

release v1.0.0 same
release v1.1.0 broken-migration
release v1.2.0 never-healthy
release v1.2.1 broken-postgres
release v1.3.0 slow-migration
release v1.4.0 same "$releases:v1.3.0"
release v1.5.0 fails-when-open "$releases:v1.3.0"
broken_digest=$(digest v1.1.0)
docker tag "$releases:v1.4.0" "$releases:latest"
docker push -q "$releases:latest" >/dev/null
# as on a server: the image has to be downloaded
docker rmi --force "$releases:v1.0.0" >/dev/null

mkdir "$ELORA_HOME"
docker run --rm --user 0 -v "$ELORA_HOME:/out" "$image" server-files
"$elora" install --image "$releases:v1.0.0" --domain localhost --http --port "$port" >"$work/output" 2>&1 || fail "install"
grep -q "^ELORA_IMAGE=$releases@sha256:" "$ELORA_HOME/compose.env" || fail "the image is not fixed by digest"
sql "INSERT INTO \"user\" (username, balance) VALUES ('kept', 12345)"
revision=$(sql 'SELECT version_num FROM alembic_version')
running_since=$(started)
unchanged install v1.0.0

# --- refused before anything stops
refused "older version" "older" v0.9.0
refused "invalid version" "not a valid" 'v1.1.0;id'
refused "invalid digest" "not a valid" v1.1.0 sha256:abc
refused "digest of another version" "is v1.1.0, not v1.2.0" v1.2.0 "$broken_digest"
refused "unknown digest" "could not be downloaded" v1.1.0 "sha256:$(printf '0%.0s' {1..64})"
mkdir "$work/bin"
printf '#!/bin/sh\necho Avail\necho 1000000000\n' >"$work/bin/df"
chmod +x "$work/bin/df"
# a broken-into database must not be able to run commands here
sql "CREATE FUNCTION pg_database_size(text) RETURNS text LANGUAGE sql AS \$\$ SELECT 'home[\$(touch $work/taken-over)]' \$\$"
PATH="$work/bin:$PATH" refused "full disk" "free space" v1.1.0
[ ! -e "$work/taken-over" ] || fail "the database ran a command on the server"
sql "DROP FUNCTION public.pg_database_size(text)"
printf 'version=v1.1.0\nstep=migrate\nbackup=/some/backup\n' >"$ELORA_HOME/update.state"
refused "after an interrupted update" "elora restore /some/backup" v1.1.0
if grep -q "new orders" "$work/output"; then fail "a warning about orders that cannot exist"; fi
sed -i 's/^step=.*/step=open/' "$ELORA_HOME/update.state"
refused "after an update interrupted when open" "new orders" v1.1.0
rm "$ELORA_HOME/update.state"
unchanged "after the refusals" v1.0.0

# --- fails, and goes back by itself
update "broken migration" 20 v1.1.0 "$broken_digest"
unchanged "broken migration" v1.0.0
running_since=$(started)
refused "older version again" "older" v0.9.0
grep -q "broken on purpose" "$ELORA_HOME/last-run.log" || fail "a refused update removed the log of the failed one"
update "never healthy" 20 v1.2.0
unchanged "never healthy" v1.0.0
update "database does not start" 20 v1.2.1
unchanged "database does not start" v1.0.0
# the server went down at that point, and the operator runs the command they are told to
backup=$(find "$ELORA_HOME/backups" -mindepth 1 -maxdepth 1 | sort | tail -n 1)
printf 'version=v1.2.1\nstep=migrate\nbackup=%s\n' "$backup" >"$ELORA_HOME/update.state"
sed -i 's/^    shm_size: 128mb/&\n    command: [postgres, -c, "no_such_setting=1"]/' "$ELORA_HOME/compose.yaml"
timeout 600 "$elora" restore "$backup" >"$work/output" 2>&1 || fail "restore when the new database does not start"
unchanged "restore when the new database does not start" v1.0.0
same "databases" "$(sql "SELECT string_agg(datname, ',' ORDER BY datname) FROM pg_database WHERE NOT datistemplate")" elora_db,postgres

# --- the connection drops during the migration, which takes ten seconds
setsid "$elora" update v1.3.0 >"$work/output" 2>&1 &
caller=$!
for _ in $(seq 120); do
  grep -q '^step=migrate' "$ELORA_HOME/update.state" 2>/dev/null && break
  sleep 0.5
done
grep -q '^step=migrate' "$ELORA_HOME/update.state" || fail "the migration did not start"
kill -9 -- "-$caller"
wait "$caller" 2>/dev/null || true
code=0
curl -s --max-time 5 "$url/" -o /dev/null || code=$?
same "public port during an update" "$code" 7
flock --timeout 150 "$ELORA_HOME/.lock" true || fail "the update did not end"
revision=7e5700000001
unchanged "dropped connection" v1.3.0

# --- good, with the newest release
update "newest release" 0
unchanged "newest release" v1.4.0
same "check mode after an update" "$(docker exec "$(container elora)" printenv ELORA_CHECK_MODE)" 0
messages=$(docker logs "$(container elora)" 2>&1)
grep -q "Application started successfully" <<<"$messages" || fail "jobs did not start"
running_since=$(started)
update "same version again" 0
same "same version again: Elora kept running" "$(started)" "$running_since"

# --- fails after customers could use it: the owner decides
# started as the deploy key does, after sudo
code=0
timeout 600 "$ELORA_HOME/elora-deploy" "deploy v1.5.0 $(digest v1.5.0)" >"$work/output" 2>&1 || code=$?
same "fails when open: exit code" "$code" 30
command=$(grep -o "elora restore $ELORA_HOME/backups/[^ ]*" "$work/output") || fail "no restore command"
same "no automatic restore" "$(sed -n 's/^ELORA_VERSION=//p' "$ELORA_HOME/compose.env")" v1.5.0
"$elora" restore "${command#elora restore }" >"$work/output" 2>&1 || fail "the printed command"
unchanged "restored by hand" v1.4.0

echo "All checks passed."
