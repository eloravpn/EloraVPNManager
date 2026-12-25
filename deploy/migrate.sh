# shellcheck shell=bash
# shellcheck disable=SC2034,SC2154 # shares variables with elora
# Moves an installation made by install.sh into Docker. `elora migrate` loads this file
# and gives it the functions and settings of `elora`. The old database and folder are
# only read. $home/migrate.state remembers how far the move is:
#   rehearsed  a rehearsal succeeded; its image is the one to switch to
#   switching  the switch is at work, the old version can always come back
#   open       Elora in Docker is allowed to start with bots, jobs and customers
#   done       it did
#   back       the old version runs again
# At most one Elora with bots exists at any time: the old one is blocked before `open`,
# and unblocked only after the one in Docker has stopped.

migrate_usage() {
  cat <<'USAGE'
Move a server that was installed with install.sh into Docker, in this order:
elora migrate check [options]
    Look for problems. Changes nothing.
elora migrate rehearse [options]
    Try the move with a copy of the data, while the old version keeps running.
elora migrate prepare-https
    Get the HTTPS certificate before the switch. Needs free ports 80 and 443.
elora migrate switch
    Stop the old version, copy its data and start Elora in Docker. If something
    fails before customers can reach it, the old version comes back by itself.
    Exit codes: 0 switched, 10 refused and nothing changed, 20 failed and the old
    version runs again, 30 failed and you have to decide.
elora migrate go-back
    Save the data in Docker, stop it, and start the old version with its old data.
Options, remembered by a successful rehearsal:
    --from <folder>     the old installation (default /opt/elora-vpn)
    --service <name>    its systemd service (default elora-vpn)
    --stop <service>    also stop this one in the switch, for example nginx. Can be repeated
    --image <image>     another image than the latest release
USAGE
}

read_move() { # name
  setting "$1" "$home/migrate.state" 2>/dev/null || true
}

save_move() { # step
  step=$1
  cat >"$home/migrate.state.new" <<STATE
step=$step
from=$from
service=$service
stops=${stops[*]}
image=$image
listen=$listen
address=$address
backup=$saved
STATE
  mv "$home/migrate.state.new" "$home/migrate.state"
}

load_move() {
  step=$(read_move step)
  from=$(read_move from)
  service=$(read_move service)
  image=$(read_move image)
  listen=$(read_move listen)
  address=$(read_move address)
  saved=$(read_move backup)
  read -ra stops <<<"$(read_move stops)"
}

# --- the old installation

is_running() { systemctl is-active --quiet "$1"; }

as_postgres() { # program, arguments...
  # a folder this user may enter
  (cd / && exec env -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE \
    runuser -u postgres -- "$1" --port="$old_port" "${@:2}")
}

old_sql() { as_postgres psql -XAtq -v ON_ERROR_STOP=1 --dbname="$old_database"; }

# Python in the image, without network, with one old file mounted.
read_with_image() { # file, code
  docker run --rm --network none --user 0 --volume "$1:/old/file:ro" --entrypoint python "$image" -c "$2"
}

old_env() { setting "$1" /dev/stdin <<<"$env_lines"; }

# As Elora does it: what the panel saved wins, unless it is empty.
old_setting() {
  local value
  value=$(setting "$1" /dev/stdin <<<"$saved_lines")
  # the panel saves an empty value as None
  case ${value// /} in '' | [Nn]one) value=$(old_env "$1") ;; esac
  echo "$value"
}

read_old() {
  local tool version
  for tool in curl flock ss systemctl runuser psql pg_dump; do
    command -v "$tool" >/dev/null || die "$tool is not installed."
  done
  [ -f "$from/.env" ] || die "$from is not an old installation: there is no $from/.env. See: --from"
  # Docker would read a colon as the end of the path
  [[ $from != *:* ]] || die "$from has a colon in its name."
  env_lines=$(read_with_image "$from/.env" '
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

values = dotenv_values("/old/file")
for key, value in values.items():
    print(key + "=" + " ".join((value or "").splitlines()))
try:
    url = make_url(values.get("SQLALCHEMY_DATABASE_URL") or "sqlite://")
except Exception:  # its message contains the password
    raise SystemExit("SQLALCHEMY_DATABASE_URL is not valid.")
print("old_driver=" + url.get_backend_name())
print("old_host=" + (url.host or "localhost"))
print("old_port=" + str(url.port or 5432))
print("old_database=" + (url.database or ""))
') || die "$from/.env cannot be read."
  [ "$(old_env old_driver)" = postgresql ] || die "The old version does not use PostgreSQL. This cannot be moved."
  case $(old_env old_host) in
    localhost | 127.0.0.1 | ::1) ;;
    *) die "The old database is on another server. This cannot be moved automatically." ;;
  esac
  old_port=$(old_env old_port)
  old_database=$(old_env old_database)
  version=$(old_sql <<<'SHOW server_version_num') || die "The old database '$old_database' does not answer."
  [ "$((version / 10000))" -le 17 ] || die "The old PostgreSQL is newer than 17, the one in Docker."
  version=$(cd / && runuser -u postgres -- pg_dump --version | grep -oE '[0-9]+' | sed -n 1p)
  [ "$version" -le 17 ] || die "pg_dump is newer than 17, the PostgreSQL in Docker."
  saved_lines=$(old_sql <<<"SELECT key || '=' || translate(value, E'\r\n', '  ') FROM config_settings WHERE value IS NOT NULL") ||
    die "The settings in the old database cannot be read."
  listen=$(old_setting UVICORN_PORT)
  listen=${listen:-8000}
  [[ $listen =~ ^[0-9]+$ ]] || die "The old UVICORN_PORT is not a number."
  # with a socket file, it has no port
  [ -z "$(old_setting UVICORN_UDS)" ] || listen=
}

# --- the address of customers' links

will_stop() { # systemd unit
  local unit
  for unit in "$service" "${stops[@]}"; do
    [ "$1" != "${unit%.service}.service" ] || return 0
  done
  return 1
}

# Customers' HTTPS ends somewhere else, which stays: a CDN, or a program on this server
# that the switch does not stop. It connects to the old version's own port over HTTPS.
https_in_front() {
  local at
  one_address=
  [ "$scheme" = https ] && [ -n "$listen" ] && [ "$listen" != "$port" ] || return 1
  ! will_stop "$(port_owner "$port" '')" || return 1
  # a port for this server only must not become public
  at=$(ss -Hltn "sport = :$listen" | awk '$4 !~ /^(127\.|\[::1\])/ { print $4 }' | sed -n 1p)
  [ -n "$at" ] || return 1
  if [[ $at =~ ^(\*|0\.0\.0\.0|\[::\]): ]]; then at=localhost:$listen; else one_address=${at%:*}; fi
  # asked, not read from the settings: with a bad certificate, the old version uses HTTP
  curl -ks --max-time 10 -o /dev/null "https://$at/"
}

# The whole path of the old version's certificate or key.
old_file() { # setting
  local path
  path=$(old_setting "$1")
  [[ $path = /* ]] || path=$from/$path
  echo "$path"
}

# Sets `address`, its scheme, domain and port, and `sites` and `publish` for compose.env.
# `in_front` is set when the old port and certificate have to stay.
plan_address() {
  local link
  link=$(old_setting SUBSCRIPTION_BASE_URL)
  if ! [[ $link =~ ^(https?)://([A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?)(:([0-9]{1,5}))?(/.*)?$ ]]; then
    problem "SUBSCRIPTION_BASE_URL is '$link'. The switch needs the address in customers' links, for example https://panel.example.com:8080/api/sub"
    return 1
  fi
  scheme=${BASH_REMATCH[1]}
  domain=${BASH_REMATCH[2]}
  port=${BASH_REMATCH[5]}
  if [[ $domain = localhost || $domain = 127.* ]]; then
    problem "SUBSCRIPTION_BASE_URL is $domain, which customers cannot reach. Set the real address in the old panel's settings."
    return 1
  fi
  [[ ${BASH_REMATCH[6]} = /api/sub* ]] ||
    note "The links do not start with /api/sub: something in front of the old version changes the path. Such links will stop working."

  https=1
  publish=
  in_front=
  [ "$scheme" != https ] || port=${port:-443}
  if https_in_front; then
    if [ -n "$one_address" ]; then
      problem "Something in front of the old version, such as a CDN, connects to it, and it listens only on $one_address. Docker would open port $listen on every address of this server. If that is acceptable, set UVICORN_HOST to 0.0.0.0 in the old panel's settings or $from/.env, and restart $service."
      return 1
    fi
    # any name, as before
    in_front=1
    https=
    sites="https://:$listen"
    publish=$listen
  elif [ "$scheme" = https ]; then
    if [[ $domain =~ ^[0-9.]+$ ]]; then
      problem "The links use HTTPS with an IP address. Elora in Docker needs a domain for HTTPS."
      return 1
    elif [ "$port" = 80 ]; then
      problem "The links use HTTPS on port 80, which is not possible in Docker."
      return 1
    fi
    sites=$domain
    if [ "$port" != 443 ]; then
      sites+=", $domain:$port"
      publish=$port
    fi
  else
    port=${port:-80}
    if [ "$port" = 443 ]; then
      problem "The links use HTTP on port 443, which is not possible in Docker."
      return 1
    elif [[ $domain =~ ^[0-9.]+$ ]]; then
      https=
      sites="http://:$port"
      publish=$port
    elif [ "$port" = 80 ]; then
      # with http://:80 as well, Caddy would redirect the domain to HTTPS
      sites="$domain, http://$domain"
      note "Links that contain the server's IP address instead of $domain will stop working."
    else
      # any name, as before: old links can have the IP address
      sites="$domain, http://:$port"
      publish=$port
    fi
  fi
  address=$scheme://$domain:$port
}

# Health at the address of the old links, through Caddy on this server.
address_answers() {
  if has_own_certificate; then
    # like what is in front: at the old port, whatever is in the certificate
    is_healthy "https://127.0.0.1:$(setting ELORA_PORT)" --insecure
  else
    is_healthy "$address" --connect-to "::127.0.0.1:"
  fi
}

is_healthy() { # address, options of curl...
  # a redirect is not an answer: clients that read subscription links may not follow it
  [ "$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "${@:2}" "$1/api/health")" = 200 ]
}

wait_for() { # seconds, command...
  local end=$((SECONDS + $1))
  shift
  until "$@"; do
    [ "$SECONDS" -lt "$end" ] || return 1
    sleep 2
  done
}

# --- check

good() { say "ok:      $*"; }
note() { say "note:    $*"; }
problem() {
  say "PROBLEM: $*"
  problems=$((problems + 1))
}

listens() { [ -n "$(ss -Hltn "sport = :$1")" ]; }

# The systemd unit that listens on a port, empty when nothing does.
port_owner() { # port, udp
  local line kind=-t
  [ -z "$2" ] || kind=-u
  line=$(ss -Hlnp "$kind" "sport = :$1")
  [ -n "$line" ] || return 0
  if [[ $line =~ pid=([0-9]+) ]]; then
    ps -o unit= -p "${BASH_REMATCH[1]}" | tr -d ' '
  else
    echo "an unknown program"
  fi
}

check_port() { # port, udp
  local owner
  owner=$(port_owner "$1" "${2:-}")
  set -- "$1${2:+/$2}"
  if [ -z "$owner" ]; then
    good "port $1 is free"
    return
  fi
  if will_stop "$owner"; then
    good "port $1 is used by $owner, which the switch stops"
    case $1 in 80 | 443 | 443/udp) early_https= ;; esac
    return
  fi
  if [ "$owner" = docker.service ] && [ -d "$home/https" ]; then
    good "port $1 is used by prepare-https"
    return
  fi
  problem "port $1 is used by $owner. If only the old Elora needs it, add --stop ${owner%.service}. If something else needs it, it must use another port."
}

check_domain() {
  local addresses own address
  addresses=$(getent ahosts "$domain" | awk '{ print $1 }' | sort -u) || true
  own=" 127.0.0.1 ::1 $(hostname -I) $(curl -fsS --max-time 5 https://api.ipify.org 2>/dev/null || true) "
  if [ -z "$addresses" ]; then
    problem "The domain $domain has no address."
    return
  fi
  for address in $addresses; do
    [[ $own = *" $address "* ]] ||
      note "$domain points to $address, which does not look like this server. HTTPS certificates need a domain that points here. A proxy in front, such as Cloudflare, must use HTTPS to reach this server."
  done
}

check_in_front() {
  local cert until
  note "Something in front of the old version, such as a CDN, answers customers at port $port and connects to port $listen over HTTPS. So port $listen stays, with the same certificate, and nothing has to change in front. If there is nothing in front, SUBSCRIPTION_BASE_URL is wrong: correct it first."
  cert=$(old_file UVICORN_SSL_CERTFILE)
  if [ ! -r "$(old_file UVICORN_SSL_KEYFILE)" ] || ! until=$(openssl x509 -in "$cert" -noout -enddate); then
    problem "The old version's certificate $cert or its key cannot be read."
    return
  fi
  until=${until#*=}
  if openssl x509 -in "$cert" -noout -checkend 0 >&2; then
    note "The certificate is valid until $until, and Elora in Docker does not renew it. If what is in front checks certificates, replace it before that day: see the guide."
  else
    note "The certificate has expired, on $until. What is in front must go on accepting that: do not turn on a check of the origin's certificate."
  fi
}

check_local_addresses() {
  local key hosts
  # names only: the values can contain passwords
  for key in $(printf '%s\n%s\n' "$env_lines" "$saved_lines" | grep -E '^[A-Za-z0-9_]+=.*(localhost|127\.0\.0\.)' | cut -d= -f1 | sort -u); do
    case $key in
      SQLALCHEMY_DATABASE_URL | SUBSCRIPTION_BASE_URL | UVICORN_* | old_*) continue ;;
      TELEGRAM_PROXY_URL | HTTP_PROXY | HTTPS_PROXY | ALL_PROXY | http_proxy | https_proxy | all_proxy)
        [[ $(old_setting "$key") =~ localhost|127\.0\.0\. ]] || continue
        problem "$key is an address of this server itself, which Elora cannot reach from Docker. Change it in the old panel's settings, or in $from/.env, to an address that also works from outside."
        ;;
      *) note "The setting $key contains an address of this server itself. In Docker, that is not the server." ;;
    esac
  done
  hosts=$(old_sql <<'SQL'
SELECT quote_literal(coalesce(name, domain, ip, id::text)) || CASE WHEN enable THEN '' ELSE ' (disabled)' END FROM host
WHERE concat_ws(' ', domain, ip, api_path) ~* '(localhost|127\.0\.0\.)' ORDER BY enable, name
SQL
  ) || die "The x-ui servers in the old database cannot be read."
  while IFS= read -r key; do
    case $key in
      '') ;;
      *' (disabled)') note "The x-ui server $key has an address of this server itself." ;;
      *) problem "The x-ui server $key has an address of this server itself, which Elora cannot reach from Docker. Change it in the old panel to the server's public address." ;;
    esac
  done <<<"$hosts"
}

check_base_url() {
  local base
  base=$(old_setting CUSTOM_BASE_URL)
  [ -n "$base" ] || return 0
  if [ -n "$https" ] && [[ $base = http://* ]]; then
    note "CUSTOM_BASE_URL starts with http://, so the panel will not work at https://$domain. After the switch, empty it in Settings."
  fi
  if [[ $base =~ ^https?://([^/:]+) ]] && [ "${BASH_REMATCH[1]}" != "$domain" ]; then
    note "CUSTOM_BASE_URL uses another name, ${BASH_REMATCH[1]}. After the switch, empty it in Settings, or add that name to ELORA_SITES in $home/compose.env."
  fi
}

free_space_needed() { # copies of the database
  local size
  size=$(old_sql <<<"SELECT pg_catalog.pg_database_size('$old_database'::name)")
  # Bash would run commands hidden in something else than a number
  [[ $size =~ ^[0-9]+$ ]] || die "The database's size is unknown."
  echo $(($1 * size + 3000000000))
}

# Reads the old installation and reports. Sets everything the other steps need.
inspect() {
  local folder needed
  problems=0
  early_https=1
  read_old
  say "Old version: $(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$from/version.py" 2>/dev/null || true)  New version: $(image_version "$image")"
  folder=$(systemctl show --property=WorkingDirectory --value "$service")
  if [ "$folder" != "$from" ]; then
    problem "The service $service does not run $from. See: --service"
  elif ! is_running "$service"; then
    problem "The old version does not run: systemctl status $service"
  else
    good "$service runs $from"
  fi
  for folder in "${stops[@]}"; do
    systemctl cat "$folder" >/dev/null 2>&1 || problem "There is no service $folder."
  done
  needed=$(free_space_needed 3)
  if (need_free_space "$needed"); then good "free disk space"; else problems=$((problems + 1)); fi
  if plan_address; then
    good "customers' links: $address"
    good "Elora in Docker will answer at: $sites"
    if [ -n "$https" ]; then
      check_domain
      check_port 80
      check_port 443
      check_port 443 udp # published too, for HTTP/3
    fi
    [ -z "$publish" ] || check_port "$publish"
    [ -z "$in_front" ] || check_in_front
    [ -n "$in_front" ] || [ "${listen:-$port}" = "$port" ] ||
      note "The old version also answers on port $listen itself. That stops. Customers' links with that port will not open any more, and the panel needs the address above."
    [ -n "$in_front" ] || [ "$scheme" != https ] ||
      note "Links with another name than $domain will not open any more. Add other names to ELORA_SITES in $home/compose.env after the switch."
    # the old port still answers to every name
    [ -n "$in_front" ] || check_base_url
  fi
  check_local_addresses
}

need_no_problems() {
  inspect
  [ "$problems" -eq 0 ] || die "Problems found: $problems. Solve them first."
}

# --- copy and compare

# The files of Elora in Docker, into $home.
place_files() { # sites, published port, extra lines of compose.env...
  local code=0
  new_stage
  docker run --rm --user 0 -v "$stage:/out" "$image" server-files >&2
  cat >"$stage/compose.env" <<SETTINGS
# Read by Docker Compose, not by Elora. compose.env.example explains each line.
ELORA_IMAGE=$image
ELORA_VERSION=$(image_version "$image")
ELORA_SITES=$1
ELORA_PORT=$2
ELORA_TZ=$(server_timezone)
POSTGRES_PASSWORD=$(openssl rand -hex 32)
SETTINGS
  [ $# -le 2 ] || printf '%s\n' "${@:3}" >>"$stage/compose.env"
  install -m 600 -o "$app_user" -g "$app_user" "$from/.env" "$stage/.env"
  if [ -f "$from/static/config.json" ]; then
    # 3: the same as a new installation has
    read_with_image "$from/static/config.json" '
import json, sys

old, new = (json.load(open(path)) for path in ("/old/file", "/app/static/config.json"))
for config in (old, new):
    config.pop("BASE_URL", None)  # Elora fills it in
sys.exit(3 if old == new else 0)
' >&2 || code=$?
    case $code in
      0) install -m 644 "$from/static/config.json" "$stage/config.json" ;;
      3) ;;
      *) die "$from/static/config.json cannot be read." ;;
    esac
  fi
  use_stage
}

# The certificate that what is in front already accepts.
place_certificate() {
  install -d -m 700 "$home/certificate"
  install -m 600 "$(old_file UVICORN_SSL_CERTFILE)" "$home/certificate/cert.pem"
  install -m 600 "$(old_file UVICORN_SSL_KEYFILE)" "$home/certificate/key.pem"
}

figures_query="SELECT table_name || '=' ||
  (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]
  FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE';
SELECT 'balance=' || coalesce(sum((to_jsonb(u) ->> 'balance')::numeric), 0) FROM \"user\" u;"

new_figures() {
  compose exec -T postgres psql -XAtq -v ON_ERROR_STOP=1 -U elora -d elora_db <<<"$figures_query" | LC_ALL=C sort
}

# What a migration must never change.
key_figures() { grep -E '^(account|balance|order|payment|transaction|user)=' <<<"$1"; }

need_same() { # when, expected, actual
  [ "$2" = "$3" ] ||
    die "The copy differs from the original $1 (< original, > copy):
$(diff <(echo "$2") <(echo "$3") | grep '^[<>]')"
}

# Copies the old data into the new, empty database, migrates it and compares.
copy_data() {
  local snapshot before after input
  # The old version can still be writing: count and copy the same moment.
  coproc holder { old_sql; }
  # shellcheck disable=SC2154 # set by coproc
  input=${holder[1]}
  echo "BEGIN ISOLATION LEVEL REPEATABLE READ; SELECT pg_export_snapshot();" >&"$input"
  read -r -t 60 snapshot <&"${holder[0]}" || die "The old database gives no snapshot."
  [[ $snapshot =~ ^[0-9A-F-]+$ ]] || die "The old database gives no snapshot."
  before=$({
    echo "BEGIN ISOLATION LEVEL REPEATABLE READ; SET TRANSACTION SNAPSHOT '$snapshot';"
    echo "$figures_query"
  } | old_sql | LC_ALL=C sort)
  as_postgres pg_dump --format=custom --no-owner --no-acl --snapshot="$snapshot" --dbname="$old_database" </dev/null |
    compose exec -T postgres pg_restore -U elora -d elora_db --no-owner --no-acl --single-transaction >&2 ||
    die "The data could not be copied."
  exec {input}>&-

  after=$(new_figures)
  need_same "after copying" "$before" "$after"
  say "Preparing the database..."
  compose run --rm -T elora migrate </dev/null >&2 || die "The database could not be prepared for the new version."
  after=$(new_figures)
  need_same "after preparing the database" "$(key_figures "$before")" "$(key_figures "$after")"
  say "Same in the old and the new database: $(key_figures "$after" | tr '\n' ' ')"
}

try_new_version() {
  say "Checking the new version, without bots, jobs and customers..."
  ELORA_CHECK_MODE=1 up_healthy --no-deps elora || die "The new version does not work with this data. See: $real_home/last-run.log"
}

# --- rehearse

remove_rehearsal() {
  home="$real_home/rehearsal"
  project="$real_project-rehearsal"
  if [ -f "$home/compose.env" ]; then compose down --volumes --remove-orphans >&2; fi
  rm -rf "$home"
  home=$real_home
  project=$real_project
}

undo_rehearsal() {
  compose logs --tail 60 elora >&2
  remove_rehearsal
  say "The rehearsal failed. The old version was not touched. Details: $home/last-run.log"
}

migrate_rehearse() {
  local started=$SECONDS
  detach
  need_no_problems
  say "Rehearsing with a copy of the data. The old version keeps running..."
  remove_rehearsal
  install -d -m 700 "$home/rehearsal"
  undo=undo_rehearsal
  home="$real_home/rehearsal"
  project="$real_project-rehearsal"
  # no bots and jobs for every start, and no way out of its network either
  place_files "http://:80" "" ELORA_CHECK_MODE=1
  printf '\nnetworks:\n  default:\n    internal: true\n' >>"$home/compose.yaml"
  start_postgres || die "The database in Docker does not start."
  copy_data
  try_new_version
  undo=
  remove_rehearsal
  # after `go-back`, its backup still counts
  if [ "$step" = back ]; then save_move back; else save_move rehearsed; fi
  say "The rehearsal succeeded in $((SECONDS - started)) seconds. The switch takes about as long, and Elora is offline meanwhile."
  if [ -n "$https" ] && [ -n "$early_https" ]; then
    say "Next: elora migrate prepare-https"
  else
    say "Next: elora migrate switch"
  fi
}

# --- prepare-https

has_certificate() { curl -sS --max-time 10 --connect-to "::127.0.0.1:" "https://$domain/" >/dev/null; }

remove_early_https() {
  if [ -d "$real_home/https" ]; then
    home="$real_home/https"
    compose rm --stop --force caddy >&2 || true
    home=$real_home
    rm -rf "${home:?}/https"
  fi
}

undo_prepare_https() {
  compose logs --tail 60 caddy >&2
  remove_early_https
  say "HTTPS could not be prepared. The old version was not touched. Details: $home/last-run.log"
}

migrate_prepare_https() {
  case $step in
    rehearsed | back) ;;
    *) die "First run: elora migrate rehearse" ;;
  esac
  detach
  need_no_problems
  if [ -z "$https" ]; then
    say "Elora needs no new certificate for customers' links. Next: elora migrate switch"
    return
  fi
  [ -n "$early_https" ] ||
    die "The old version uses port 80 or 443, so the certificate can only be requested during the switch."
  say "Requesting the certificate for $domain..."
  remove_early_https
  install -d -m 700 "$home/https"
  undo=undo_prepare_https
  home="$real_home/https"
  # the domain only: the old version still has its own port
  place_files "$domain" ""
  # Compose creates the volumes of every service. An empty database volume would look
  # like an installation, so this file has none.
  sed -i 's|- postgres_data:/|- /|; /^  postgres_data:$/d' "$home/compose.yaml"
  compose up -d --no-deps caddy >&2
  wait_for 180 has_certificate || die "There is no valid certificate for $domain after three minutes."
  home=$real_home
  undo=
  say "https://$domain has a valid certificate. Until the switch it shows an error page. Next: elora migrate switch"
}

# --- switch

# Bots, jobs, a certbot hook or install.sh could start the old version again. This holds
# until $home/old-version-off is removed.
block_old() {
  local unit
  touch "$home/old-version-off"
  install -d -m 755 "/etc/systemd/system/$service.service.d"
  printf '# Elora runs in Docker. Removed by: elora migrate go-back\n[Unit]\nConditionPathExists=!%s\n' \
    "$home/old-version-off" >"/etc/systemd/system/$service.service.d/moved-to-docker.conf"
  chmod 644 "/etc/systemd/system/$service.service.d/moved-to-docker.conf"
  systemctl daemon-reload
  for unit in "$service" "${stops[@]}"; do systemctl disable "$unit" >&2; done
}

old_answers() { is_running "$service" && { [ -z "$listen" ] || listens "$listen"; }; }

start_old() {
  local unit
  rm -f "$home/old-version-off" "/etc/systemd/system/$service.service.d/moved-to-docker.conf"
  rmdir "/etc/systemd/system/$service.service.d" 2>/dev/null
  systemctl daemon-reload
  systemctl reset-failed "$service" 2>/dev/null
  for unit in "$service" "${stops[@]}"; do
    systemctl enable "$unit" >&2
    systemctl start "$unit" >&2
  done
  wait_for "$wait_seconds" old_answers
}

in_docker() { # service of compose.yaml
  docker ps --all --quiet --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.service=$1"
}

database_volume() {
  docker volume ls -q --filter "label=com.docker.compose.project=$project" \
    --filter label=com.docker.compose.volume=postgres_data
}

# Removes what the switch created. Certificates and backups stay.
remove_new() {
  local name
  for name in elora postgres; do
    in_docker "$name" | xargs -r docker rm --force --volumes >&2 || return
  done
  database_volume | xargs -r docker volume rm >&2 || return
  rm -f "$home/.env" "$home/compose.env" "$home/config.json"
  rm -rf "${home:?}/certificate"
}

need_no_installation() {
  if [ -e "$home/compose.env" ] || [ -e "$home/.env" ] || [ -n "$(database_volume)" ]; then
    die "Elora in Docker is already installed in $home, and it is not from a move. Nothing was changed. If it holds nothing you need, remove it first."
  fi
}

undo_switch() {
  if [ -z "$offline" ]; then
    code=10
    forget_switch
    say "Nothing was changed. The old version keeps running. Details: $home/last-run.log"
    return
  fi
  say "The switch failed. Starting the old version..."
  compose logs --tail 60 elora >&2
  # the one in Docker is in check mode, without bots, but must not stay
  in_docker elora | xargs -r docker rm --force >&2
  if start_old; then
    code=20
    say "The old version runs again, with the same data. Why it failed: $home/last-run.log"
  else
    code=30
    say "The old version did not start. Its data is unchanged. See: systemctl status $service"
  fi
  forget_switch
}

# Without the cleaning up, the next switch must not take the rest for an installation.
# In `switching` it cleans up first.
forget_switch() {
  if remove_new; then
    save_move "$step_before"
  else
    say "Docker did not remove the copy. The next switch does it."
  fi
}

old_stays_off() {
  code=30
  say "Elora is offline. After solving the problem, run again: elora migrate switch"
}

switch_opened() {
  code=30
  say "Elora in Docker is started, but it does not work properly at $address. See: elora status, elora logs"
  say "A new certificate can take some minutes: elora logs caddy"
  say "To finish when it works: elora migrate switch"
  say "To go back to the old version, and lose what was added since the switch: elora migrate go-back"
}

open_new() {
  undo=switch_opened
  say "Starting Elora..."
  start
  wait_for 120 address_answers
  remove_unused_https
  save_move "done"
  undo=
  if [ "$home" = /opt/elora ] && [ ! -e /usr/local/bin/elora ]; then
    ln -s "$home/elora" /usr/local/bin/elora
  fi
  say "Elora runs in Docker, at $address"
  if has_own_certificate && ! is_healthy "$address"; then
    say "But $address does not open from this server. Try it on another device now. What is in front must connect to port $(setting ELORA_PORT) over HTTPS, and accept the old certificate."
  fi
  say "Now log in, open a customer's subscription link, and send the bot a message."
  say "If something is wrong, go back at once: elora migrate go-back"
}

# Its container was replaced by the real one.
remove_unused_https() { rm -rf "${home:?}/https"; }

migrate_switch() {
  local unit
  offline=
  case $step in
    rehearsed | switching | back | open) ;;
    "done") die "This server was switched already." ;;
    *) die "First run: elora migrate rehearse" ;;
  esac
  detach
  if [ "$step" = open ]; then
    # the old version is blocked already
    open_new
    return
  fi
  if [ "$step" = back ] && [ ! -f "$saved/db.dump" ] && [ -n "$(database_volume)" ]; then
    die "The data in Docker from before going back has no backup, and the switch would delete it. If you do not need it: docker volume rm $(database_volume)"
  fi
  [ "$step" != rehearsed ] || need_no_installation
  if [ "$step" = switching ]; then
    say "The last switch was interrupted. First the old version comes back..."
    undo=old_stays_off
    in_docker elora | xargs -r docker rm --force >&2
    start_old || die "The old version does not start. See: systemctl status $service"
    undo=refuse_update
  fi
  need_no_problems

  step_before=$step
  [ "$step" != switching ] || step_before=rehearsed
  save_move switching
  undo=undo_switch
  remove_new
  # What is likely to fail comes first, while the old version still runs.
  place_files "$sites" "$publish"
  [ -z "$in_front" ] || place_certificate
  install -d -m 700 "$home/backups"
  compose pull --quiet --policy missing caddy postgres >&2
  compose run --rm --no-deps -T caddy caddy validate --config /etc/caddy/Caddyfile </dev/null >&2 ||
    die "Caddy does not accept the address."
  start_postgres || die "The database in Docker does not start."

  say "Switching. Elora is offline from here..."
  offline=1
  for unit in "$service" "${stops[@]}"; do systemctl stop "$unit" >&2; done
  ! is_running "$service" || die "$service does not stop."
  copy_data
  try_new_version

  block_old
  save_move open
  open_new
}

# --- go back

# Elora in Docker works: do not stop it for an old version that cannot start.
need_old_version() {
  local image=$image current
  current=$(setting ELORA_IMAGE)
  image=${current:-$image} # the one that is certainly still here
  systemctl cat "$service" >/dev/null 2>&1 || die "The service $service does not exist any more. Nothing was changed."
  read_old
}

# The old version did not start after all, and nobody has used it.
return_to_docker() {
  local unit
  say "The old version does not start. Starting Elora in Docker again..."
  for unit in "$service" "${stops[@]}"; do systemctl stop "$unit" >&2; done
  ! is_running "$service" || die "$service does not stop."
  block_old
  save_move open
  start
  save_move "done"
  undo=
  die "The old version did not start, so Elora in Docker runs again, with all its data. See: journalctl -u $service"
}

undo_go_back() {
  code=30
  say "Going back failed. Details: $home/last-run.log"
  say "To try again: elora migrate go-back"
  [ "$step" != open ] || say "To start Elora in Docker again: elora migrate switch"
}

migrate_go_back() {
  local name
  case $step in
    rehearsed | back)
      remove_early_https
      start_old || die "The old version does not start. See: systemctl status $service"
      say "The old version runs. There is nothing else to go back from."
      return
      ;;
    switching | open | "done") ;;
    *) die "This server was not switched." ;;
  esac
  detach
  [ "$step" = switching ] || need_old_version
  undo=undo_go_back
  say "Going back to the old version. What was added or changed since the switch is not in it."
  for name in caddy elora; do in_docker "$name" | xargs -r docker stop >&2; done
  [ -z "$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=elora)" ] ||
    die "Elora in Docker does not stop."
  saved=
  if [ "$step" = switching ]; then
    # otherwise the next switch cleans up
    if remove_new; then step=rehearsed; fi
  else
    # customers wait: a broken database in Docker must not keep the old version off
    if saved=$(start_postgres && make_backup >&2 && echo "$saved"); then
      say "The data from Docker is saved in $saved"
      say "Copy that folder to another computer: after another switch it is the only copy."
    else
      saved=
      say "The data in Docker could not be backed up. It stays in the Docker volume $(database_volume)."
    fi
    # the volume stays
    in_docker postgres | xargs -r docker stop >&2 || true
    in_docker postgres | xargs -r docker rm >&2 || true
    step=back
  fi
  remove_early_https
  save_move "$step"
  if ! start_old; then
    [ "$step" != back ] || return_to_docker
    die "The old version does not start. See: systemctl status $service"
  fi
  undo=
  say "The old version runs again, with its data from before the switch."
}

# --- the command

cmd_migrate() {
  local action=${1:-help} pinned wanted=''
  shift || true
  real_home=$home
  real_project=$project
  code=0
  stops=()
  saved=
  step=
  listen=
  address=
  case $action in
    check | rehearse)
      from=/opt/elora-vpn
      service=elora-vpn
      while [ $# -gt 0 ]; do
        [ $# -gt 1 ] || die "$1 needs a value, or is unknown. See: elora migrate help"
        case $1 in
          --from) from=${2%/} ;;
          --service) service=${2%.service} ;;
          --stop) stops+=("${2%.service}") ;;
          --image) wanted=$2 ;;
          *) die "Unknown option $1. See: elora migrate help" ;;
        esac
        shift 2
      done
      [[ "$service ${stops[*]}" =~ ^[A-Za-z0-9@._\ -]+$ ]] || die "That is not the name of a service."
      [[ " ${stops[*]} " != *" docker "* ]] || die "--stop docker would stop the new Elora too."
      [[ $from = /* ]] || die "--from needs a whole path, such as /opt/elora-vpn"
      ;;
    prepare-https | switch | go-back)
      [ $# -eq 0 ] || die "$action takes no options. Those of the rehearsal are used."
      ;;
    help | -h | --help)
      migrate_usage
      return
      ;;
    *) die "Unknown command migrate $action. See: elora migrate help" ;;
  esac
  need_docker

  if [ "$action" = check ]; then
    pin_image "$wanted"
    image=$pinned
    need_no_problems
    say "No problems found. Next: elora migrate rehearse"
    return
  fi

  case $action in
    # a lost connection must not end these
    switch)
      stage=
      undo=refuse_update
      as_service migrate switch
      ;;
    go-back) as_service migrate go-back ;;
  esac
  lock
  case $action in
    rehearse)
      case $(read_move step) in
        switching | open | "done") die "The switch was already started. See: elora migrate help" ;;
        back)
          step=back
          saved=$(read_move backup)
          ;;
        *) need_no_installation ;;
      esac
      pin_image "$wanted"
      image=$pinned
      migrate_rehearse
      ;;
    prepare-https)
      load_move
      migrate_prepare_https
      ;;
    switch)
      load_move
      migrate_switch
      ;;
    go-back)
      load_move
      migrate_go_back
      ;;
  esac
}
