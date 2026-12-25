#!/usr/bin/env bash
# Checks that the deploy key can start an update and nothing else.
# Usage, as root on a throwaway Linux machine: deploy/tests/deploy_key_test.sh
# It creates the user elora-deploy and starts its own SSH server, and removes both.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run it as root" >&2; exit 1; }
if id elora-deploy >/dev/null 2>&1; then
  echo "this machine already has the user elora-deploy" >&2
  exit 1
fi

source=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
# not in /tmp, or in /opt on GitHub's machines: everyone can write there, which the
# command must refuse
ELORA_HOME=$(mktemp -d /srv/elora-test.XXXXXX)
export ELORA_HOME
chmod 755 "$ELORA_HOME"
digest="sha256:$(printf 'a%.0s' {1..64})"
server=

finish() {
  code=$?
  trap - EXIT
  [ -z "$server" ] || kill "$server" 2>/dev/null || true
  [ "$code" -eq 0 ] || cat "$work/sshd.log" "$work/output" 2>/dev/null || true
  userdel --remove elora-deploy >/dev/null 2>&1 || true
  rm -f /etc/sudoers.d/elora-deploy
  rm -rf "$work" "$ELORA_HOME"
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

install -m 755 "$source/elora" "$source/elora-deploy" "$ELORA_HOME/"

# --- which commands it accepts
mkdir "$work/bin"
install -d -o 65534 "$work/calls"
cat >"$work/bin/sudo" <<SH
#!/bin/sh
echo "\$*" >>"$work/calls/sudo"
exit 20
SH
chmod 755 "$work" "$work/bin" "$work/bin/sudo"
ask() { # command; as the deploy user would, so not as root
  local code=0
  setpriv --reuid 65534 --regid 65534 --clear-groups env PATH="$work/bin:$PATH" SSH_ORIGINAL_COMMAND="$1" \
    "$ELORA_HOME/elora-deploy" >"$work/output" 2>&1 || code=$?
  echo "$code"
}

same "a valid command returns the update's exit code" "$(ask "deploy v1.2.3 $digest")" 20
[ -s "$work/calls/sudo" ] || fail "a valid command did not call sudo"
rm "$work/calls/sudo"
for command in "" bash "deploy latest" "deploy v1.2.3" "deploy v1.2.3 sha256:abc" \
  "deploy v1.2.3 $digest; id" "deploy v1.2.3 $digest"$'\n' "deploy v1.2.3 $digest"$'\n'"id" \
  "deploy v1.2.3"$'\n'" $digest" " deploy v1.2.3 $digest" "deploy  v1.2.3 $digest" \
  "deploy v1.2.3-rc.1 $digest" "deploy v1.2.3 $digest --no-backup"; do
  same "refused: $(printf %q "$command")" "$(ask "$command")" 64
  [ ! -e "$work/calls/sudo" ] || fail "it called sudo"
done

# --- over a real SSH connection
ssh-keygen -q -t ed25519 -N '' -f "$work/key" -C 'comment'
ssh-keygen -q -t ed25519 -N '' -f "$work/other-key"
ssh-keygen -q -t ed25519 -N '' -f "$work/host-key"

refuse_key() { # name, file
  if "$ELORA_HOME/elora" install-deploy-key "$2" >"$work/output" 2>&1; then fail "$1: accepted"; fi
  if id elora-deploy >/dev/null 2>&1; then fail "$1: created the user"; fi
  echo "ok: refused: $1"
}
refuse_key "a private key" "$work/key"
{ printf 'command="sh" '; cat "$work/key.pub"; } >"$work/options.pub"
refuse_key "a key with options" "$work/options.pub"
cat "$work/key.pub" "$work/other-key.pub" >"$work/two.pub"
refuse_key "two keys" "$work/two.pub"
chmod o+w "$ELORA_HOME"
refuse_key "a folder others can write to" "$work/key.pub"
chmod o-w "$ELORA_HOME"
chown 65534 "$ELORA_HOME/elora"
refuse_key "a script root does not own" "$work/key.pub"
chown 0 "$ELORA_HOME/elora"

# SSH would not find the new key, and an old one there could still open a shell
useradd --system --no-create-home --home-dir "$work/other-home" elora-deploy
if "$ELORA_HOME/elora" install-deploy-key "$work/key.pub" >"$work/output" 2>&1; then
  fail "it accepted a user with another home folder"
fi
echo "ok: refused: a user with another home folder"
userdel elora-deploy

# through a link that its owner could change later
ln -s "$ELORA_HOME" "$work/link"
ELORA_HOME="$work/link" "$work/link/elora" install-deploy-key "$work/key.pub" >"$work/output" 2>&1 || fail "through a link"
if grep -q "$work" /etc/sudoers.d/elora-deploy; then fail "the sudo rule contains the link"; fi
echo "ok: the sudo rule has the real folder"

"$ELORA_HOME/elora" install-deploy-key "$work/other-key.pub" >"$work/output" 2>&1 || fail "first key"
"$ELORA_HOME/elora" install-deploy-key "$work/key.pub" >"$work/output" 2>&1 || fail "second key"

# what the user could change to get more rights
home=$(getent passwd elora-deploy | cut -d: -f6)
same "files the deploy user can change" \
  "$(find "$home" "$ELORA_HOME" /etc/sudoers.d/elora-deploy ! -type l \( ! -user 0 -o -perm /022 \))" ""
visudo -cq || fail "the sudo rules are broken"
same "groups" "$(id -Gn elora-deploy)" elora-deploy
rule=$(sudo -l -U elora-deploy | grep NOPASSWD | xargs)
same "sudo rule" "$rule" "(root) NOPASSWD: $ELORA_HOME/elora-deploy"

# from here `elora` only reports how it was called
cat >"$ELORA_HOME/elora" <<'SH'
#!/bin/sh
echo "uid=$(id -u) home=$ELORA_HOME args=$*"
exit 30
SH

port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])')
cat >"$work/sshd_config" <<CONFIG
Port $port
ListenAddress 127.0.0.1
HostKey $work/host-key
PidFile none
UsePAM yes
PasswordAuthentication no
KbdInteractiveAuthentication no
AllowTcpForwarding yes
AcceptEnv *
CONFIG
mkdir -p /run/sshd
/usr/sbin/sshd -D -e -f "$work/sshd_config" 2>"$work/sshd.log" &
server=$!
echo "[127.0.0.1]:$port $(cat "$work/host-key.pub")" >"$work/known_hosts"
connect() { # key, ssh arguments...
  timeout 20 ssh -n -F none -i "$1" -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile="$work/known_hosts" \
    -o ConnectionAttempts=10 -p "$port" "${@:2}" 2>"$work/output"
}

code=0
answer=$(connect "$work/key" elora-deploy@127.0.0.1 "deploy v1.2.3 $digest") || code=$?
same "exit code over SSH" "$code" 30
same "what runs as root" "$answer" "uid=0 home=$ELORA_HOME args=update v1.2.3 $digest"

code=0
connect "$work/key" elora-deploy@127.0.0.1 "id" >/dev/null || code=$?
same "another command" "$code" 64
code=0
connect "$work/key" elora-deploy@127.0.0.1 >/dev/null || code=$?
same "a shell" "$code" 64
code=0
connect "$work/key" -N -o ExitOnForwardFailure=yes -R 0:127.0.0.1:22 elora-deploy@127.0.0.1 >/dev/null || code=$?
same "a tunnel" "$code" 255
code=0
connect "$work/other-key" elora-deploy@127.0.0.1 "deploy v1.2.3 $digest" >/dev/null || code=$?
same "the replaced key" "$code" 255
answer=$(connect "$work/key" -o SetEnv="ELORA_HOME=$work" elora-deploy@127.0.0.1 "deploy v1.2.3 $digest") || true
same "variables from the client" "$answer" "uid=0 home=$ELORA_HOME args=update v1.2.3 $digest"

echo "All checks passed."
