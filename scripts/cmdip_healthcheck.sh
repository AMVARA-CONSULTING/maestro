#!/usr/bin/env bash
# Read-only health of Maestro → amvara8 → amvfirewall → CMDIP path.
set -euo pipefail

ok=0
fail=0

pass() { echo "[OK]  $*"; ok=$((ok + 1)); }
bad()  { echo "[FAIL] $*"; fail=$((fail + 1)); }

echo "=== CMDIP bridge health ($(date -u +%Y-%m-%dT%H:%MZ)) ==="

if ssh -o BatchMode=yes -o ConnectTimeout=10 amvara8 'true' 2>/dev/null; then
  pass "ssh amvara8"
else
  bad "ssh amvara8"
fi

if ssh -o BatchMode=yes -o ConnectTimeout=10 amvfirewall 'hostname' 2>/dev/null | grep -qi amv; then
  pass "ssh amvfirewall (ProxyJump amvara8)"
else
  bad "ssh amvfirewall"
fi

a8_out="$(ssh -o BatchMode=yes -o ConnectTimeout=10 amvara8 \
  'systemctl is-active openvpn-server@server 2>/dev/null; ping -c1 -W2 10.8.0.2 >/dev/null && echo peer_ok || echo peer_fail; ping -c1 -W2 192.168.2.15 >/dev/null && echo lan_ok || echo lan_fail' 2>/dev/null || true)"

echo "$a8_out" | grep -qx 'active' && pass "amvara8 openvpn-server@server active" || bad "amvara8 openvpn-server@server"
echo "$a8_out" | grep -q 'peer_ok' && pass "amvara8 ping 10.8.0.2 (site peer)" || bad "amvara8 ping 10.8.0.2"
echo "$a8_out" | grep -q 'lan_ok' && pass "amvara8 ping 192.168.2.15" || bad "amvara8 ping 192.168.2.15"

fw_out="$(ssh -o BatchMode=yes -o ConnectTimeout=10 amvfirewall \
  'systemctl is-active openvpn-client@amvara-site 2>/dev/null; ping -c1 -W2 192.168.1.11 >/dev/null && echo fg_ok || echo fg_fail; for h in swoealvpcog01.dewoe.tbintra.net swoealvplb02.dewoe.tbintra.net; do timeout 2 bash -c "echo >/dev/tcp/$h/22" 2>/dev/null && echo open:$h || echo closed:$h; done' 2>/dev/null || true)"

echo "$fw_out" | grep -qx 'active' && pass "amvfirewall openvpn-client@amvara-site active" || bad "amvfirewall openvpn-client@amvara-site"
echo "$fw_out" | grep -q 'fg_ok' && pass "FortiGate 192.168.1.11" || bad "FortiGate 192.168.1.11"
echo "$fw_out" | grep -q 'open:swoealvpcog01' && pass "CMDIP cog01 :22" || bad "CMDIP cog01 :22"
echo "$fw_out" | grep -q 'open:swoealvplb02' && pass "CMDIP lb02 :22" || bad "CMDIP lb02 :22"

if [[ -f /root/howtocmdip/.env ]]; then
  pass "/root/howtocmdip/.env present"
else
  bad "/root/howtocmdip/.env missing"
fi
command -v sshpass >/dev/null && pass "sshpass installed" || bad "sshpass missing"

echo "=== summary: ok=$ok fail=$fail ==="
[[ "$fail" -eq 0 ]]
