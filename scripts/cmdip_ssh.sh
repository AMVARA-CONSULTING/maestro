#!/usr/bin/env bash
# SSH into a CMDIP host via amvfirewall (password from /root/howtocmdip/.env).
# Never prints the password. Default posture: operator/agent must keep sessions read-only.
set -euo pipefail

ENV_FILE="${CMDIP_ENV_FILE:-/root/howtocmdip/.env}"
USER_NAME="${CMDIP_SSH_USER:-EWOE_LXUX_a_ROEBERR}"

usage() {
  cat <<'EOF'
Usage:
  cmdip_ssh.sh <host-alias|fqdn|ip> [-- <remote command…>]
  cmdip_ssh.sh --list

Examples:
  cmdip_ssh.sh cmdip-cog01 -- hostname
  cmdip_ssh.sh swoealvpcog01.dewoe.tbintra.net -- 'uptime'

Password file: /root/howtocmdip/.env  (key: password=…). Never echo it.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" || $# -lt 1 ]]; then
  usage
  exit 0
fi

if [[ "${1}" == "--list" ]]; then
  cat <<'EOF'
cmdip-cog01   swoealvpcog01.dewoe.tbintra.net  53.213.98.95
cmdip-cog02   swoealvpcog02.dewoe.tbintra.net  53.213.98.96
cmdip-cog-b01 swoeblvpcog01.dewoe.tbintra.net  53.213.98.97
cmdip-lb01    swoealvplb01.dewoe.tbintra.net   53.213.98.98
cmdip-lb02    swoealvplb02.dewoe.tbintra.net   53.213.98.99
EOF
  exit 0
fi

TARGET="$1"
shift
if [[ "${1:-}" == "--" ]]; then
  shift
fi

case "$TARGET" in
  cmdip-cog01) HOST="swoealvpcog01.dewoe.tbintra.net" ;;
  cmdip-cog02) HOST="swoealvpcog02.dewoe.tbintra.net" ;;
  cmdip-cog-b01) HOST="swoeblvpcog01.dewoe.tbintra.net" ;;
  cmdip-lb01) HOST="swoealvplb01.dewoe.tbintra.net" ;;
  cmdip-lb02) HOST="swoealvplb02.dewoe.tbintra.net" ;;
  *) HOST="$TARGET" ;;
esac

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE (password=…). Refusing." >&2
  exit 2
fi
if ! command -v sshpass >/dev/null 2>&1; then
  echo "sshpass not installed on lu-zero." >&2
  exit 2
fi

# shellcheck disable=SC1090
set -a
# Source only; do not print.
source "$ENV_FILE"
set +a

PASS_VAL="${password:-${PASSWORD:-${CMDIP_SSH_PASSWORD:-}}}"
if [[ -z "${PASS_VAL}" ]]; then
  echo "No password= in $ENV_FILE." >&2
  exit 2
fi

export SSHPASS="$PASS_VAL"
unset PASS_VAL password PASSWORD CMDIP_SSH_PASSWORD

SSH_BASE=(
  sshpass -e ssh
  -o ProxyJump=amvfirewall
  -o PreferredAuthentications=password
  -o PubkeyAuthentication=no
  -o NumberOfPasswordPrompts=1
  -o StrictHostKeyChecking=accept-new
  -o ConnectTimeout=20
  "${USER_NAME}@${HOST}"
)

if [[ $# -gt 0 ]]; then
  exec "${SSH_BASE[@]}" "$@"
else
  exec "${SSH_BASE[@]}"
fi
