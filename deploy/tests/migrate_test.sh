#!/usr/bin/env bash
# Moves a real v1.27.3, installed the old way, into Docker with `elora migrate`.
# Usage, as root on a throwaway Linux machine with systemd and PostgreSQL:
#   OLD_PYTHON=<python 3.9 to 3.11> deploy/tests/migrate_test.sh <image>
# Uses ports 80 and 443 and one free port. It has its own service, database, folder and
# Docker project, and removes them at the end. There are no tokens and no x-ui servers.
set -euo pipefail

image=${1:?usage: migrate_test.sh <image>}
[ "$(id -u)" -eq 0 ] || { echo "run it as root" >&2; exit 1; }

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
chmod 755 "$work"
export ELORA_HOME="$work/elora"
export COMPOSE_PROJECT_NAME="elora-move-test-$$"
export ELORA_WAIT_SECONDS=60
elora="$ELORA_HOME/elora"
old="$work/old version"
service="elora-move-test-$$"
database="elora_move_test_$$"
domain=panel.localhost
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])')
old_url="http://127.0.0.1:$port"
cdn_domain="$service.test"
bad_image="$COMPOSE_PROJECT_NAME:bad"

in_project() { docker "$1" ls -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME${3:-}" ${2:+"$2"}; }

finish() {
  code=$?
  trap - EXIT
  if [ "$code" -ne 0 ]; then
    echo "--- FAILED, programs that hold ports:"
    ss -tulpn || true
    echo "--- last output and log lines:"
    tail -n 40 "$work/output" "$ELORA_HOME/last-run.log" "$ELORA_HOME/migrate.state" 2>/dev/null || true
    journalctl -u "$service" -n 40 --no-pager || true
    for container in $(in_project container --all) "$service-cdn"; do
      docker logs --tail 40 "$container" 2>&1 || true
    done
  fi
  docker rm --force "$service-cdn" >/dev/null 2>&1 || true
  sed -i "/ $cdn_domain\$/d" /etc/hosts
  systemctl disable --now "$service" >/dev/null 2>&1 || true
  rm -rf "/etc/systemd/system/$service.service" "/etc/systemd/system/$service.service.d"
  systemctl daemon-reload
  for suffix in '' -rehearsal; do
    in_project container --all "$suffix" | xargs -r docker rm --force --volumes >/dev/null || true
    in_project volume '' "$suffix" | xargs -r docker volume rm >/dev/null || true
    in_project network '' "$suffix" | xargs -r docker network rm >/dev/null || true
  done
  docker rmi --force "$bad_image" >/dev/null 2>&1 || true
  (cd / && runuser -u postgres -- psql -qc "DROP DATABASE IF EXISTS $database" -c "DROP ROLE IF EXISTS $database") || true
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

migrate() { # name, expected exit code, arguments...
  local code=0
  timeout 600 "$elora" migrate "${@:3}" >"$work/output" 2>&1 || code=$?
  same "$1: exit code" "$code" "$2"
}

says() { grep -qF -- "$1" "$work/output" || fail "the output does not say '$1': $(cat "$work/output")"; }
silent_about() { if grep -qF -- "$1" "$work/output" "$ELORA_HOME/last-run.log" 2>/dev/null; then fail "the output contains '$1'"; fi; }

old_sql() { (cd / && runuser -u postgres -- psql -d "$database" -XAtqc "$1"); }
container() { docker ps -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME" --filter "label=com.docker.compose.service=$1"; }
new_sql() { docker exec -i "$(container postgres)" psql -U elora -d elora_db -XAtqc "$1"; }
users="SELECT string_agg(username || ':' || balance, ',' ORDER BY username) FROM \"user\""
http() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 --retry 20 --retry-delay 1 --retry-all-errors "$@" || true; }
move_state() { sed -n 's/^step=//p' "$ELORA_HOME/migrate.state" 2>/dev/null; }

old_runs() { # name: the old version answers, with its data, and Docker's does not run
  same "$1: old service" "$(systemctl is-active "$service") $(systemctl is-enabled "$service")" "active enabled"
  same "$1: old version answers" "$(http -k "$old_url/api/admin/token" -d username=admin --data-urlencode "password=$password")" 200
  same "$1: old data" "$(old_sql "$users")" "$old_users"
  same "$1: Elora in Docker" "$(container elora)" ""
}

# --- the old way: the released zip, a virtual environment, PostgreSQL and systemd
systemctl start postgresql
curl -fsSL --retry 5 -o "$work/old.zip" \
  https://github.com/NaderJafari/EloraVPNManager/releases/download/v1.27.3/elora-vpn-backend.zip
echo "24f7dc17eb46c3384d8788de2d4214fb6dd502270bfb90e1cc211a5696595109  $work/old.zip" | sha256sum --check --quiet
unzip -q "$work/old.zip" -d "$old"
"${OLD_PYTHON:-python3}" -m venv "$old/venv"
"$old/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$old/requirements.txt"
(cd / && runuser -u postgres -- psql -q -c "CREATE ROLE $database LOGIN PASSWORD 'secret'" -c "CREATE DATABASE $database OWNER $database")
old_port=$(old_sql 'SHOW port')
# shellcheck disable=SC2016 # the app must get these characters
password='a $HOME "b" #c \d'
cat >"$old/.env" <<SETTINGS
# a comment
SUDO_USERNAME = "admin"
SUDO_PASSWORD = '$password'
JWT_SECRET_KEY=0123456789012345678901234567890123456789
UVICORN_HOST=0.0.0.0
UVICORN_PORT = $port
SQLALCHEMY_DATABASE_URL = "postgresql+psycopg2://$database:secret@localhost:$old_port/$database"
SUBSCRIPTION_BASE_URL=http://$domain:$port/api/sub
# not every hour: it adds rows while the test counts them
CLUB_CAMPAIGN_RUN_CRON="0 0 29 2 *"
SETTINGS
chmod 600 "$old/.env"
echo '__version__ = "1.27.3"' >"$old/version.py" # install.sh writes it
sed -i 's/"BASE_NAME": *"[^"]*"/"BASE_NAME": "My own name"/' "$old/static/config.json"
grep -q "My own name" "$old/static/config.json"
(cd "$old" && venv/bin/alembic upgrade head >"$work/output" 2>&1) || fail "the old version's migrations"
cat >"/etc/systemd/system/$service.service" <<UNIT
[Service]
WorkingDirectory=$old
ExecStart="$old/venv/bin/python" main.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --quiet --now "$service"
old_sql "
  INSERT INTO \"user\" (username, balance) VALUES ('ali', 12000), ('sara', 345);
  INSERT INTO host_zone (id, name) VALUES (77, 'test');
  INSERT INTO \"order\" (user_id, host_zone_id, status, total)
    SELECT id, 77, (enum_range(NULL::orderstatus))[1], 500 FROM \"user\" WHERE username = 'ali'"
old_users=ali:12000,sara:345
old_env=$(sha256sum "$old/.env")
old_runs "before"
old_pid=$(systemctl show -p MainPID --value "$service")
for name in $(old_sql "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"); do
  echo "$name $(old_sql "SELECT count(*) FROM \"$name\"")"
done | LC_ALL=C sort >"$work/old-counts"

mkdir "$ELORA_HOME"
docker run --rm --user 0 -v "$ELORA_HOME:/out" "$image" server-files
options=(--from "$old" --service "$service" --image "$image")

# --- check changes nothing
files=$(find "$ELORA_HOME" | sort)
migrate "check" 0 check "${options[@]}"
says "http://$domain:$port"
says "Old version: 1.27.3"
old_sql "
  INSERT INTO config_settings (key, value, value_type) VALUES ('TELEGRAM_PROXY_URL', 'socks5://me:hidden@127.0.0.1:9', 'str');
  INSERT INTO host (id, host_zone_id, name, domain, ip, port, enable, type)
    SELECT 77, 77, 'local x-ui', 'localhost', '127.0.0.1', 1, true, (enum_range(NULL::hosttype))[1]"
migrate "local addresses" 1 check "${options[@]}"
says TELEGRAM_PROXY_URL
says "local x-ui"
silent_about hidden
old_sql "DELETE FROM host; DELETE FROM config_settings WHERE key = 'TELEGRAM_PROXY_URL'"
migrate "a missing folder" 1 check "${options[@]}" --from "$work/nothing"
says "$work/nothing"
python3 -c 'import socket, time; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("", 443)); time.sleep(300)' &
server=$!
sleep 1
migrate "UDP port 443 is busy" 1 check "${options[@]}"
says "443/udp"
kill "$server"
wait "$server" 2>/dev/null || true
migrate "stopping Docker" 1 check "${options[@]}" --stop docker
says "--stop"
same "files after the checks" "$(find "$ELORA_HOME" | sort)" "$files"

# --- wrong order, and an installation that is not ours
migrate "switch without a rehearsal" 10 switch
says "rehearse"
echo "ELORA_VERSION=v9.9.9" >"$ELORA_HOME/compose.env"
migrate "a fresh installation" 1 rehearse "${options[@]}"
says "already"
same "the fresh installation is untouched" "$(cat "$ELORA_HOME/compose.env")" "ELORA_VERSION=v9.9.9"
rm "$ELORA_HOME/compose.env"

# --- rehearse
docker build -q --build-arg "BASE=$image" --build-arg VERSION=v9.0.0 --build-arg KIND=loses-balances \
  -t "$bad_image" "$here/fixtures" >/dev/null
migrate "rehearse a version that changes balances" 1 rehearse "${options[@]}" --image "$bad_image"
says "balance"
same "no approval to switch" "$(move_state)" ""
migrate "rehearse" 0 rehearse "${options[@]}"
says "balance=12345"
says "seconds"
same "containers after the rehearsal" "$(in_project container --all -rehearsal)$(in_project container --all)" ""
same "volumes after the rehearsal" "$(in_project volume '' -rehearsal)$(in_project volume)" ""
[ ! -e "$ELORA_HOME/rehearsal" ] || fail "the rehearsal left a copy of the settings"
same "the old version was not restarted" "$(systemctl show -p MainPID --value "$service")" "$old_pid"
old_runs "rehearsal"

# --- HTTPS before the switch. Caddy signs .localhost names itself: trust it.
caddy=$(sed -n 's/^    image: \(caddy:.*\)/\1/p' "$ELORA_HOME/compose.yaml")
docker volume create --label "com.docker.compose.project=$COMPOSE_PROJECT_NAME" --label com.docker.compose.volume=caddy_data \
  "${COMPOSE_PROJECT_NAME}_caddy_data" >/dev/null
docker run -d --name "$service-ca" -v "${COMPOSE_PROJECT_NAME}_caddy_data:/data" "$caddy" \
  caddy reverse-proxy --from "$domain" --to 127.0.0.1:1 >/dev/null
for _ in $(seq 30); do
  docker cp "$service-ca:/data/caddy/pki/authorities/local/root.crt" "$work/root.crt" >/dev/null 2>&1 && break
  sleep 1
done
docker rm --force "$service-ca" >/dev/null
[ -s "$work/root.crt" ] || fail "Caddy has no certificate authority"
cat /etc/ssl/certs/ca-certificates.crt "$work/root.crt" >"$work/ca.crt"
export CURL_CA_BUNDLE="$work/ca.crt"
python3 -m http.server 443 --bind 0.0.0.0 >/dev/null 2>&1 &
server=$!
sleep 1
migrate "port 443 is busy" 1 prepare-https
says "443"
kill "$server"
wait "$server" 2>/dev/null || true
migrate "prepare HTTPS" 0 prepare-https
same "Caddy answers with a certificate" "$(http "https://$domain/" --retry 0)" 502
same "no database volume yet" "$(in_project volume | grep -c postgres || true)" 0
old_runs "HTTPS prepared"
code=0
"$elora" update >"$work/output" 2>&1 || code=$?
[ "$code" -ne 0 ] || fail "an update during the move"
says "elora migrate"
echo "ok: no update during the move"

# --- a switch that fails brings the old version back
sed -i "s|^image=.*|image=$bad_image|" "$ELORA_HOME/migrate.state"
migrate "switch to a version that changes balances" 20 switch
says "balance"
old_runs "failed switch"
same "volumes after the failed switch" "$(in_project volume | grep -c postgres || true)" 0
same "HTTPS is still prepared" "$(http "https://$domain/" --retry 0)" 502

# --- the same, and Docker cannot remove the copy either
mkdir "$work/bin"
cat >"$work/bin/docker" <<WRAPPER
#!/bin/sh
[ "\$1 \$2" != "volume rm" ] || exit 1
exec $(command -v docker) "\$@"
WRAPPER
chmod +x "$work/bin/docker"
PATH="$work/bin:$PATH" migrate "failed switch that cannot clean up" 20 switch
old_runs "failed switch that cannot clean up"
same "the next switch has to clean up" "$(move_state) $(in_project volume | grep -c postgres || true)" "switching 1"
sed -i "s|^image=.*|image=$image|" "$ELORA_HOME/migrate.state"

# --- switch, after that unfinished one. The connection drops meanwhile.
setsid "$elora" migrate switch >"$work/output" 2>&1 &
caller=$!
for _ in $(seq 240); do
  [ "$(systemctl is-active "$service")" = active ] || break
  sleep 0.5
done
[ "$(systemctl is-active "$service")" != active ] || fail "the old version was not stopped"
kill -9 -- "-$caller"
wait "$caller" 2>/dev/null || true
flock --timeout 300 "$ELORA_HOME/.lock" true || fail "the switch did not end"
same "switch" "$(move_state)" "done"
switched() { # name
  same "$1: old service" "$(systemctl is-active "$service") $(systemctl is-enabled "$service")" "inactive disabled"
  same "$1: check mode" "$(docker exec "$(container elora)" printenv ELORA_CHECK_MODE)" 0
}
switched "switch"
same "data" "$(new_sql "$users")" "$old_users"
# a newer version may add tables
while read -r name _; do
  echo "$name $(new_sql "SELECT count(*) FROM \"$name\"" </dev/null)" # or it reads the list
done <"$work/old-counts" >"$work/new-counts"
diff "$work/old-counts" "$work/new-counts" || fail "rows were lost"
echo "ok: rows of every table"
same "HTTP on the old port" "$(http "http://$domain:$port/api/health")" 200
same "HTTP on the old port, with the IP address" "$(http "http://127.0.0.1:$port/api/health")" 200
same "HTTPS" "$(http "https://$domain/api/health")" 200
same "log in with the old password" "$(http "https://$domain/api/admin/token" -d username=admin --data-urlencode "password=$password")" 200
curl -s "https://$domain/static/config.json" | grep -q "My own name" || fail "config.json was not carried over"
echo "ok: config.json"
same "settings file" "$(sha256sum <"$ELORA_HOME/.env")" "$(sha256sum <"$old/.env")"
same "settings file's mode" "$(stat -c '%a %u' "$ELORA_HOME/.env")" "600 10001"
same "the old settings file" "$(sha256sum "$old/.env")" "$old_env"
[ ! -e "$ELORA_HOME/https" ] || fail "the folder of prepare-https was left behind"
# as a hook of certbot does
systemctl restart "$service"
same "the old version stays off" "$(systemctl is-active "$service" || true)" inactive
"$elora" status >"$work/output" 2>&1 || fail "status after the switch"
migrate "switch twice" 10 switch

# --- going back to an old version that is gone or broken must not stop this one
running=$(container elora)
mv "$old/.env" "$work/old.env"
migrate "go back without the old folder" 1 go-back
same "Elora kept running" "$(container elora)" "$running"
mv "$work/old.env" "$old/.env"
mv "$old/main.py" "$work/main.py"
migrate "go back to a broken version" 1 go-back
says "runs again"
same "still switched" "$(move_state)" "done"
switched "go back to a broken version"
same "data after the failed go-back" "$(new_sql "$users")" "$old_users"
same "HTTPS after the failed go-back" "$(http "https://$domain/api/health")" 200
mv "$work/main.py" "$old/main.py"

# --- go back, even when the database in Docker is down
new_sql "INSERT INTO \"user\" (username, balance) VALUES ('new', 1)"
docker stop "$(container postgres)" >/dev/null
migrate "go back" 0 go-back
says "since the switch"
old_runs "go back"
backup=$(find "$ELORA_HOME/backups" -mindepth 1 -maxdepth 1 | tail -n 1)
[ -s "$backup/db.dump" ] || fail "the data from Docker was not saved"
code=0
"$elora" restore "$backup" >"$work/output" 2>&1 || code=$?
[ "$code" -ne 0 ] || fail "a restore would start a second Elora"
same "still one Elora" "$(container elora)" ""

# --- again, now with an HTTPS address, which is saved in the panel only
old_sql "UPDATE config_settings SET value = 'https://$domain:$port/api/sub' WHERE key = 'SUBSCRIPTION_BASE_URL'"
migrate "switch again" 0 switch
switched "switch again"
same "data after switching again" "$(new_sql "$users")" "$old_users"
same "HTTPS on the old port" "$(http "https://$domain:$port/api/health")" 200
same "HTTPS on the normal port" "$(http "https://$domain/api/health")" 200

# --- a reboot between opening and the end of the switch
sed -i 's/^step=.*/step=open/' "$ELORA_HOME/migrate.state"
docker stop "$(container caddy)" "$(container elora)" >/dev/null
migrate "finish the switch" 0 switch
switched "finish the switch"
same "HTTPS after finishing" "$(http "https://$domain:$port/api/health")" 200

# --- links without a port: HTTP must not be redirected
migrate "go back again" 0 go-back
old_sql "UPDATE config_settings SET value = 'http://$domain/api/sub' WHERE key = 'SUBSCRIPTION_BASE_URL'"
migrate "switch with links on port 80" 0 switch
same "HTTP on port 80" "$(http "http://$domain/api/health")" 200
same "HTTPS next to it" "$(http "https://$domain/api/health")" 200
"$elora" backup >"$work/output" 2>&1 || fail "backup after the switch"
[ ! -e "$(tail -n 1 "$work/output")/files/migrate.state" ] || fail "the state of the move is in a backup"

# --- behind a CDN. It has the domain, port 443 and the certificate that customers see. It
# connects to the old port over HTTPS, and accepts the old certificate, which has expired.
migrate "go back from port 80" 0 go-back
cat >"$work/ca.conf" <<CONF
[ca]
default_ca = test
[test]
database = $work/ca.index
new_certs_dir = $work
rand_serial = yes
default_md = sha256
policy = any
x509_extensions = names
[any]
commonName = supplied
[names]
subjectAltName = DNS:*.example.test
CONF
touch "$work/ca.index"
openssl req -newkey rsa:2048 -nodes -subj /CN=example.test -keyout "$old/key.pem" -out "$work/request.pem" 2>/dev/null
openssl ca -batch -notext -selfsign -config "$work/ca.conf" -keyfile "$old/key.pem" -in "$work/request.pem" \
  -startdate 20250101000000Z -enddate 20250201000000Z -out "$old/cert.pem" 2>"$work/output" || fail "no expired certificate"
ln -s cert.pem "$old/fullchain.pem" # certbot has links too
printf 'UVICORN_SSL_CERTFILE=fullchain.pem\nUVICORN_SSL_KEYFILE="%s"\n' "$old/key.pem" >>"$old/.env"
old_sql "UPDATE config_settings SET value = 'https://$cdn_domain/api/sub' WHERE key = 'SUBSCRIPTION_BASE_URL'"
systemctl restart "$service"
old_url="https://127.0.0.1:$port"
old_runs "with HTTPS"

cat >"$work/cdn.Caddyfile" <<CADDY
$cdn_domain {
	tls internal
	reverse_proxy https://origin:$port {
		header_up Host {host}
		transport http {
			tls_insecure_skip_verify
		}
	}
}
CADDY
docker run -d --name "$service-cdn" --add-host origin:host-gateway \
  -v "$work/cdn.Caddyfile:/etc/caddy/Caddyfile:ro" "$caddy" >/dev/null
echo "$(docker inspect -f '{{.NetworkSettings.Networks.bridge.IPAddress}}' "$service-cdn") $cdn_domain" >>/etc/hosts
for _ in $(seq 30); do
  docker cp "$service-cdn:/data/caddy/pki/authorities/local/root.crt" "$work/cdn.crt" >/dev/null 2>&1 && break
  sleep 1
done
cat "$work/cdn.crt" >>"$work/ca.crt"
through_cdn() { http "https://$cdn_domain/api/admin/token" -d username=admin --data-urlencode "password=$password"; }
panel_api() { curl -s "https://$cdn_domain/static/config.json" | python3 -c 'import json, sys; print(json.load(sys.stdin)["BASE_URL"])'; }
served_certificate() { # options of openssl s_client...
  openssl s_client -connect "127.0.0.1:$port" "$@" </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256
}
fingerprint=$(openssl x509 -in "$old/cert.pem" -noout -fingerprint -sha256)
same "the old version through the CDN" "$(through_cdn)" 200
same "the old panel's API address" "$(panel_api)" "https://$cdn_domain/api/"

# Docker would open the port on every address
listen_on() { # address
  sed -i "s/^UVICORN_HOST=.*/UVICORN_HOST=$1/" "$old/.env"
  old_sql "UPDATE config_settings SET value = '$1' WHERE key = 'UVICORN_HOST'"
  systemctl restart "$service"
}
one_address=$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' bridge)
listen_on "$one_address"
same "the old version on one address" "$(http -k "https://$one_address:$port/api/admin/token" -d username=admin --data-urlencode "password=$password")" 200
migrate "check with one address" 1 check "${options[@]}"
says "only on $one_address"
listen_on 0.0.0.0
old_runs "on every address again"

migrate "check behind a CDN" 0 check "${options[@]}"
says "port $port stays"
says "expired"
migrate "rehearse behind a CDN" 0 rehearse "${options[@]}"
says "Next: elora migrate switch"
migrate "no certificate to prepare behind a CDN" 0 prepare-https
migrate "switch behind a CDN" 0 switch
silent_about "does not open from this server"
switched "switch behind a CDN"
same "through the CDN" "$(through_cdn)" 200
same "the panel's API address" "$(panel_api)" "https://$cdn_domain/api/"
same "certificate for the domain" "$(served_certificate -servername "$cdn_domain")" "$fingerprint"
same "certificate for another name" "$(served_certificate -servername other.name)" "$fingerprint"
same "certificate without a name" "$(served_certificate -noservername)" "$fingerprint"
same "published ports" "$(docker port "$(container caddy)" | sed 's/.*://' | sort -u)" "$port"
same "the key's mode" "$(stat -c '%a %u' "$ELORA_HOME/certificate/key.pem")" "600 0"

# --- the same after a reboot in the middle, a backup and its restore
sed -i 's/^step=.*/step=open/' "$ELORA_HOME/migrate.state"
docker stop "$(container caddy)" "$(container elora)" >/dev/null
migrate "finish the switch behind a CDN" 0 switch
"$elora" backup >"$work/output" 2>&1 || fail "backup behind a CDN"
backup=$(tail -n 1 "$work/output")
"$elora" restore "$backup" --no-backup >"$work/output" 2>&1 || fail "restore behind a CDN"
same "through the CDN after a restore" "$(through_cdn)" 200

# --- an unreachable CDN is reported, and does not undo a switch that works
docker pause "$service-cdn" >/dev/null
sed -i 's/^step=.*/step=open/' "$ELORA_HOME/migrate.state"
migrate "finish the switch without the CDN" 0 switch
says "does not open from this server"
docker unpause "$service-cdn" >/dev/null
migrate "go back behind a CDN" 0 go-back
old_runs "go back behind a CDN"
same "the old version through the CDN again" "$(through_cdn)" 200

echo "All checks passed."
