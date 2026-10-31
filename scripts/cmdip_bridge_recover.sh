#!/usr/bin/env bash
# Safe recovery for the Amvara site VPN client on amvfirewall ONLY.
# Does NOT restart OpenVPN server on amvara8.
set -euo pipefail

APPLY=0
if [[ "${1:-}" == "--apply" ]]; then
  APPLY=1
elif [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  cat <<'EOF'
Usage:
  cmdip_bridge_recover.sh           # dry-run status
  cmdip_bridge_recover.sh --apply   # restart openvpn-client@amvara-site on amvfirewall

Never restarts openvpn-server@server on amvara8.
EOF
  exit 0
fi

echo "=== bridge status (read-only) ==="
ssh -o BatchMode=yes -o ConnectTimeout=15 amvfirewall \
  'systemctl is-active openvpn-client@amvara-site; systemctl status openvpn-client@amvara-site --no-pager | head -12; ip -br a show tun0 2>/dev/null || true'

ssh -o BatchMode=yes -o ConnectTimeout=15 amvara8 \
  'systemctl is-active openvpn-server@server; ping -c1 -W2 10.8.0.2 >/dev/null && echo peer_up || echo peer_down'

if [[ "$APPLY" -ne 1 ]]; then
  echo "Dry-run only. Re-run with --apply to restart openvpn-client@amvara-site on amvfirewall."
  exit 0
fi

echo "=== applying: restart openvpn-client@amvara-site on amvfirewall ==="
ssh -o BatchMode=yes -o ConnectTimeout=20 amvfirewall \
  'sudo systemctl restart openvpn-client@amvara-site && sleep 2 && systemctl is-active openvpn-client@amvara-site && ip -br a show tun0'

ssh -o BatchMode=yes -o ConnectTimeout=15 amvara8 \
  'ping -c1 -W3 10.8.0.2 >/dev/null && echo peer_up_after || echo peer_down_after'

echo "Done. Prefer cmdip_healthcheck.sh next."
