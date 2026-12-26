#!/usr/bin/env bash
# Installs, backs up and restores Elora with the server command, as an operator does.
# Usage, as root on a throwaway Linux machine: deploy/tests/server_test.sh <image>
# Uses ports 80 and 443 and one free port. It has its own folder and Docker project,
# and removes both at the end. Bots and jobs are on, with no tokens and no data.
set -euo pipefail

image=${1:?usage: server_test.sh <image>}
[ "$(id -u)" -eq 0 ] || { echo "run it as root" >&2; exit 1; }

work=$(mktemp -d)
export ELORA_HOME="$work/elora"
export COMPOSE_PROJECT_NAME="elora-test-$$"
elora="$ELORA_HOME/elora"
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])')
url="http://localhost:$port"

in_project() { docker "$1" ls -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME" "${@:2}"; }

finish() {
  code=$?
  trap - EXIT
  if [ "$code" -ne 0 ]; then
    echo "--- FAILED, last output and log lines:"
    tail -n 40 "$work/output" 2>/dev/null || true
    echo "--- who uses ports 80 and 443:"
    ss -tuanp 'sport = :80 or sport = :443' || true
    for container in $(in_project container --all); do
      docker logs --tail 40 "$container" 2>&1 || true
    done
  fi
  in_project container --all | xargs -r docker rm --force --volumes >/dev/null || true
  in_project volume | xargs -r docker volume rm >/dev/null || true
  in_project network | xargs -r docker network rm >/dev/null || true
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

run() { # stdout and stderr go to $work/output
  "$elora" "$@" >"$work/output" 2>&1
}

refuses() { # name, expected message, command...
  if run "${@:3}"; then fail "$1: it did not refuse"; fi
  grep -q "$2" "$work/output" || fail "$1: unclear message: $(cat "$work/output")"
  echo "ok: $1"
}

container() { docker ps -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME" --filter "label=com.docker.compose.service=$1"; }
sql() { docker exec -i "$(container postgres)" psql -U elora -d elora_db -Atqc "$1"; }
users() { sql "SELECT string_agg(username, ',' ORDER BY username) FROM \"user\""; }
health() { curl -sk --max-time 10 --retry 10 --retry-delay 1 --retry-all-errors "$1/api/health"; }
setting() { sed -n "s/^$2 *= *//p" "$ELORA_HOME/$1" | tr -d '"'; }
backups() { find "$ELORA_HOME/backups" -mindepth 1 -maxdepth 1 | sort; }
fingerprint() { (cd "$ELORA_HOME" && find . -type f ! -name .lock -exec sha256sum {} + | sort -k 2); }
server_files() { docker run --rm --user 0 -v "$ELORA_HOME:/out" "$image" server-files; }

mkdir "$ELORA_HOME"
server_files
[ -x "$elora" ] || fail "server-files did not copy the elora command"

# --- wrong input
refuses "an IP address needs --http" "\-\-http" install --image "$image" --domain 192.0.2.1
refuses "a domain is checked" "not a valid" install --image "$image" --domain 'a b;id'
refuses "a port is checked" "not a valid" install --image "$image" --domain localhost --http --port 99999
refuses "nothing to back up yet" "not installed" backup

# --- a failed installation leaves nothing behind, so it can be tried again
python3 -m http.server "$port" --bind 0.0.0.0 >/dev/null 2>&1 &
server=$!
sleep 1
refuses "a busy port" "removed" install --image "$image" --domain localhost --http --port "$port"
kill "$server"
wait "$server" 2>/dev/null || true
if [ -e "$ELORA_HOME/.env" ] || [ -e "$ELORA_HOME/compose.env" ]; then fail "settings left behind"; fi
same "volumes left behind" "$(in_project volume)" ""
same "containers left behind" "$(in_project container --all)" ""

# --- install
run install --image "$image" --domain localhost --http --port "$port" || fail "install"
same "healthy" "$(health "$url")" '{"status":"ok"}'
same ".env" "$(stat -c '%a %u' "$ELORA_HOME/.env")" "600 10001"
same "compose.env" "$(stat -c '%a %u' "$ELORA_HOME/compose.env")" "600 0"
password=$(setting .env SUDO_PASSWORD)
[ "${#password}" -eq 64 ] || fail "the admin password is not 64 characters"
same "times the password is shown" "$(grep -c "$password" "$work/output")" 1
same "link address" "$(setting .env SUBSCRIPTION_BASE_URL)" "$url/api/sub"
same "log in" "$(curl -s -o /dev/null -w '%{http_code}' -d username=admin --data-urlencode "password=$password" "$url/api/admin/token")" 200

before=$(fingerprint)
refuses "a second install" "already installed" install --image "$image" --domain other.example.com
same "files after a second install" "$(fingerprint)" "$before"
same "still healthy" "$(health "$url")" '{"status":"ok"}'

run status || fail "status"
grep -q "Health: ok" "$work/output" || fail "status does not show the health"
run logs --tail 5 elora || fail "logs"
[ -s "$work/output" ] || fail "logs are empty"
echo "ok: status and logs"

# --- backup and restore
sql "INSERT INTO \"user\" (username) VALUES ('kept')"
backup=$("$elora" backup 2>"$work/output") || fail "backup"
same "backup prints its path" "$(dirname "$backup")" "$ELORA_HOME/backups"
same "backups folder" "$(stat -c '%a %u' "$ELORA_HOME/backups")" "700 0"
same "backup folder" "$(stat -c '%a' "$backup")" 700
[ -s "$backup/db.dump" ] || fail "no db.dump"

sql "DELETE FROM \"user\"; INSERT INTO \"user\" (username) VALUES ('later')"
# every user of the server can read the arguments of running programs
setting compose.env POSTGRES_PASSWORD >"$work/secret"
{
  while [ ! -e "$work/stop" ]; do cat /proc/[0-9]*/cmdline 2>/dev/null || true; done |
    grep -acFf "$work/secret" >"$work/seen" || true
} &
watcher=$!
run restore "$backup" || fail "restore"
touch "$work/stop"
wait "$watcher"
same "times the database password was visible" "$(cat "$work/seen")" 0
same "user after the restore" "$(users)" kept
same "healthy after the restore" "$(health "$url")" '{"status":"ok"}'
same "databases" "$(sql "SELECT string_agg(datname, ',' ORDER BY datname) FROM pg_database WHERE NOT datistemplate")" elora_db,postgres
# The state before the restore was saved. The connection to the server drops as soon
# as Elora is stopped: the restore still finishes.
"$elora" restore "$(backups | tail -n 1)" 2>&1 | sed '/present state is saved/q' >"$work/output" ||
  fail "restore the saved state without a terminal"
same "undo a restore" "$(users)" later

# --- a damaged backup changes nothing
cp -a "$backup" "$work/damaged"
truncate -s -200 "$work/damaged/db.dump"
refuses "a damaged backup" "Nothing was changed" restore "$work/damaged"
same "users after a damaged backup" "$(users)" later
same "healthy after a damaged backup" "$(health "$url")" '{"status":"ok"}'
refuses "a folder that is no backup" "not a backup" restore "$work"

# --- after an interrupted update Elora is offline, and a failed restore keeps it so
docker stop "$(container caddy)" "$(container elora)" >/dev/null
printf 'version=v9.9.9\nstep=migrate\nbackup=%s\n' "$backup" >"$ELORA_HOME/update.state"
refuses "a damaged backup after an interrupted update" "still offline" restore "$work/damaged"
same "Elora stays offline" "$(container caddy)$(container elora)" ""
later=$("$elora" backup 2>"$work/output") || fail "backup while offline"
run restore "$later" || fail "restore after an interrupted update"
[ ! -e "$ELORA_HOME/update.state" ] || fail "update.state was left behind"
same "healthy after an interrupted update" "$(health "$url")" '{"status":"ok"}'

# --- a restore that cannot start keeps the only copy of the data before it
busy=$(python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])')
python3 -m http.server "$busy" --bind 0.0.0.0 >/dev/null 2>&1 &
server=$!
cp -a "$backup" "$work/busy"
sed -i "s|^ELORA_PORT=.*|ELORA_PORT=$busy|; s|^ELORA_SITES=.*|ELORA_SITES=http://:$busy|" "$work/busy/files/compose.env"
refuses "a restore to a busy port" "elora_before_" restore "$work/busy" --no-backup
before=$(grep -o "elora_before_[0-9]*" "$work/output" | head -n 1)
kill "$server"
wait "$server" 2>/dev/null || true
run restore "$later" || fail "restore after a failed restore"
same "user after a failed restore" "$(users)" later
same "data from before the failed restore" "$(docker exec "$(container postgres)" psql -U elora -d "$before" -Atqc 'SELECT username FROM "user"')" later
sql "DROP DATABASE $before"

# --- one command at a time
flock "$ELORA_HOME/.lock" sleep 5 &
sleep 1
refuses "two commands at once" "Another elora command" backup
wait

# --- only the newest ten are kept
for _ in $(seq 11); do run backup || fail "backup"; done
same "backups kept" "$(backups | wc -l)" 10
[ ! -e "$backup" ] || fail "the oldest backup was kept"
newest=$(backups | tail -n 1)
echo "ok: the oldest backups are deleted"

# --- a new server: another password, address and time zone, then the old backup
cp -a "$newest" "$work/old-server"
in_project container --all | xargs docker rm --force --volumes >/dev/null
in_project volume | xargs docker volume rm >/dev/null
rm -rf "$ELORA_HOME"
mkdir "$ELORA_HOME"
server_files
run install --image "$image" --domain localhost || fail "install with HTTPS"
same "healthy over HTTPS" "$(health https://localhost)" '{"status":"ok"}'
same "link address over HTTPS" "$(setting .env SUBSCRIPTION_BASE_URL)" "https://localhost/api/sub"
sed -i 's/^ELORA_TZ=.*/ELORA_TZ=Asia\/Tehran/' "$work/old-server/files/compose.env"
# as copied by a normal user
chown -R 65534:65534 "$work/old-server"
chmod -R go+w "$work/old-server"
run restore "$work/old-server" || fail "restore on a new server"
same "server files others can change" "$(find "$ELORA_HOME" -maxdepth 1 ! -name .env \( ! -user 0 -o -perm /022 \))" ""
same "user on the new server" "$(users)" later
same "healthy on the old address" "$(health "$url")" '{"status":"ok"}'
same "database time zone" "$(sql 'SHOW timezone')" Asia/Tehran
same "admin password from the backup" "$(setting .env SUDO_PASSWORD)" "$password"
same ".env after a restore" "$(stat -c '%a %u' "$ELORA_HOME/.env")" "600 10001"

# --- a lost password
sign_in() { # password
  curl -s -o /dev/null -w '%{http_code}' -d username=admin --data-urlencode "password=$1" "$url/api/admin/token"
}
same "log in with the restored password" "$(sign_in "$password")" 200
refuses "reset-owner needs a username" "Which username" reset-owner
new=$("$elora" reset-owner admin 2>"$work/output" | sed -n 's/^Password:  //p') || fail "reset-owner"
[ -n "$new" ] || fail "reset-owner printed no password"
same "log in with the new password" "$(sign_in "$new")" 200
same "log in with the old password" "$(sign_in "$password")" 401

echo "All checks passed."
