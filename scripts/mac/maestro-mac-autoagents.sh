#!/usr/bin/env bash
# Host-level macOS Autoagents controller (Aqua / gui/<uid>).
# Discovers agent loops under SCAN_ROOTS and start/stop/status them.
# When invoked from SSH (Background), mutates go through a LaunchAgent in
# the console user's gui domain so cursor-agent can read Keychain tokens.
#
# Never stores the macOS password. Never weakens Keychain ACLs.
# Linux Autoagents are out of scope.
set -euo pipefail

export PATH="${HOME}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH}"

LABEL="${MAESTRO_MAC_AA_LABEL:-es.ldeluipy.maestro.mac-autoagents}"
SUPPORT="${MAESTRO_MAC_AA_SUPPORT:-${HOME}/Library/Application Support/maestro-mac-autoagents}"
LAUNCH_AGENTS="${HOME}/Library/LaunchAgents"
PLIST="${LAUNCH_AGENTS}/${LABEL}.plist"
INTENT="${SUPPORT}/intent.json"
RESULT="${SUPPORT}/last-result.json"
AUTH_BLOCK="${SUPPORT}/auth-blocked"
SCAN_ROOTS="${AGENT_LOOP_SCAN_ROOTS:-${HOME}/Repos}"
SCAN_DEPTH="${AGENT_LOOP_SCAN_DEPTH:-4}"
AUTH_COOLDOWN_SEC="${MAESTRO_MAC_AA_AUTH_COOLDOWN_SEC:-300}"

usage() {
  cat <<'EOF'
Usage: maestro-mac-autoagents <command> [project|all]

Host-level macOS Autoagents (gui/Aqua). Project loops stay project-owned.

Commands:
  install           Install LaunchAgent into gui/<uid>
  uninstall         Boot out + remove LaunchAgent plist
  doctor            Session + auth + LaunchAgent health
  list              Discover projects with an agent loop
  auth-probe        Authenticated cursor-agent check (Aqua)
  status [id|all]   Loop process status (SSH-safe)
  start  [id|all]   Start loop(s) in Aqua (via LaunchAgent if needed)
  stop   [id|all]   Stop loop(s)
  restart [id|all]  Stop then start
  run-intent        Internal: execute queued intent.json (LaunchAgent)

Env:
  AGENT_LOOP_SCAN_ROOTS   colon-separated roots (default: ~/Repos)
  AGENT_LOOP_SCAN_DEPTH   find maxdepth (default: 4)
  MAESTRO_MAC_AA_AUTH_COOLDOWN_SEC  skip start retries after auth fail (default 300)
EOF
}

die() { echo "FAIL: $*" >&2; exit 1; }
log() { echo "$*"; }

require_darwin() {
  [[ "$(uname -s)" == "Darwin" ]] || die "macOS only (got $(uname -s))"
}

uid_num() { id -u; }

gui_target() { echo "gui/$(uid_num)/${LABEL}"; }

session_manager() {
  launchctl managername 2>/dev/null || echo "unknown"
}

in_aqua() {
  [[ "$(session_manager)" == "Aqua" ]]
}

console_user() {
  stat -f '%Su' /dev/console 2>/dev/null || echo ""
}

ensure_support() {
  mkdir -p "$SUPPORT" "$LAUNCH_AGENTS"
}

write_json_result() {
  # write_json_result <ok|fail> <action> <message> [extra_json_object_body]
  local ok="$1" action="$2" message="$3" extra="${4:-}"
  ensure_support
  local ts
  ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  if [[ -n "$extra" ]]; then
    printf '{"ok":%s,"action":"%s","message":"%s","ts":"%s",%s}\n' \
      "$([[ "$ok" == ok ]] && echo true || echo false)" \
      "$action" "${message//\"/\\\"}" "$ts" "$extra" >"$RESULT"
  else
    printf '{"ok":%s,"action":"%s","message":"%s","ts":"%s"}\n' \
      "$([[ "$ok" == ok ]] && echo true || echo false)" \
      "$action" "${message//\"/\\\"}" "$ts" >"$RESULT"
  fi
}

# ---------- discovery (same shapes as mac-unlock helper) ----------

repo_root_from_entry() {
  local entry="$1" base dir
  base="$(basename "$entry")"
  dir="$(dirname "$entry")"
  case "$base" in
    run-agent-loop.sh) dirname "$dir" ;;
    agent-loop.sh|autoagents-loop.sh|*-agent-loop.sh|*-cursor-loop.sh)
      case "$(basename "$dir")" in
        agents|autoagents) dirname "$dir" ;;
        *)
          if [[ "$(basename "$(dirname "$dir")")" == "source" && "$(basename "$dir")" == "autoagents" ]]; then
            dirname "$(dirname "$dir")"
          else
            dirname "$dir"
          fi
          ;;
      esac
      ;;
    *) dirname "$dir" ;;
  esac
}

discover_projects() {
  local scan_root entry start stop status id root
  local -a roots
  IFS=':' read -r -a roots <<<"$SCAN_ROOTS"
  for scan_root in "${roots[@]}"; do
    [[ -n "$scan_root" && -d "$scan_root" ]] || continue
    while IFS= read -r -d '' entry; do
      root="$(repo_root_from_entry "$entry")"
      id="$(basename "$root")"
      if [[ "$(basename "$entry")" != "run-agent-loop.sh" && -x "${root}/scripts/run-agent-loop.sh" ]]; then
        continue
      fi
      start="$entry"
      stop=""
      status=""
      [[ -x "${root}/scripts/stop-agent-loop.sh" ]] && stop="${root}/scripts/stop-agent-loop.sh"
      [[ -x "${root}/scripts/agent-loop-status.sh" ]] && status="${root}/scripts/agent-loop-status.sh"
      printf '%s|%s|%s|%s|%s\n' "$id" "$root" "$start" "$stop" "$status"
    done < <(
      find "$scan_root" -maxdepth "$SCAN_DEPTH" \( \
        -path '*/scripts/run-agent-loop.sh' -o \
        -path '*/agents/agent-loop.sh' -o \
        -path '*/autoagents/autoagents-loop.sh' -o \
        -path '*/source/autoagents/autoagents-loop.sh' -o \
        -path '*/agents/*-agent-loop.sh' -o \
        -path '*/agents/*-cursor-loop.sh' \
      \) -type f -print0 2>/dev/null
    )
  done | sort -u -t'|' -k1,1
}

resolve_rows() {
  local want="${1:-all}" found=0 line id
  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    id="${line%%|*}"
    if [[ "$want" == "all" || "$want" == "$id" ]]; then
      printf '%s\n' "$line"
      found=1
    fi
  done < <(discover_projects)
  [[ "$found" -eq 1 ]] || die "no matching project '$want' under SCAN_ROOTS=$SCAN_ROOTS"
}

# ---------- auth ----------

auth_probe_direct() {
  # Meaningful auth check (not --version). Prints redacted one-liner; exit 0 if logged in.
  local out ec
  out="$(cursor-agent status 2>&1)" || true
  ec=$?
  if [[ "$ec" -eq 0 ]] && echo "$out" | grep -qiE 'logged in|authenticated'; then
    echo "$out" | sed -E 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+/<email>/g' | head -3
    return 0
  fi
  echo "$out" | sed -E 's/[A-Za-z0-9_-]{24,}/<redacted>/g' | head -5 >&2
  return 1
}

auth_blocked_active() {
  [[ -f "$AUTH_BLOCK" ]] || return 1
  local age now
  now="$(date +%s)"
  age="$(stat -f '%m' "$AUTH_BLOCK" 2>/dev/null || echo 0)"
  if (( now - age < AUTH_COOLDOWN_SEC )); then
    return 0
  fi
  rm -f "$AUTH_BLOCK"
  return 1
}

mark_auth_blocked() {
  ensure_support
  date -u +%Y-%m-%dT%H:%M:%SZ >"$AUTH_BLOCK"
}

clear_auth_blocked() {
  rm -f "$AUTH_BLOCK"
}

# ---------- LaunchAgent ----------

install_plist() {
  ensure_support
  local self
  self="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
  # Prefer installed copy under ~/.local/bin
  if [[ -x "${HOME}/.local/bin/maestro-mac-autoagents" ]]; then
    self="${HOME}/.local/bin/maestro-mac-autoagents"
  fi
  cat >"$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>LimitLoadToSessionType</key>
  <string>Aqua</string>
  <key>RunAtLoad</key>
  <false/>
  <key>KeepAlive</key>
  <false/>
  <key>ProcessType</key>
  <string>Background</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${self}</string>
    <string>run-intent</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${HOME}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>${HOME}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>HOME</key>
    <string>${HOME}</string>
  </dict>
  <key>StandardOutPath</key>
  <string>${SUPPORT}/launchd.out</string>
  <key>StandardErrorPath</key>
  <string>${SUPPORT}/launchd.err</string>
  <key>ThrottleInterval</key>
  <integer>2</integer>
  <key>ExitTimeOut</key>
  <integer>120</integer>
</dict>
</plist>
PLIST
  log "wrote $PLIST"
}

# Soft wall-clock cap around project stop/start scripts (macOS often lacks GNU timeout).
run_with_deadline() {
  local secs="$1"
  shift
  python3 - "$secs" "$@" <<'PY'
import os, sys, subprocess
secs = int(sys.argv[1])
cmd = sys.argv[2:]
try:
    subprocess.run(cmd, timeout=secs, check=False)
except subprocess.TimeoutExpired:
    sys.stderr.write(f"WARN: deadline {secs}s exceeded: {' '.join(cmd)}\n")
    sys.exit(124)
PY
}

cmd_install() {
  require_darwin
  ensure_support
  # Install self to ~/.local/bin for stable ProgramArguments path
  mkdir -p "${HOME}/.local/bin"
  local src
  src="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
  if [[ "$src" != "${HOME}/.local/bin/maestro-mac-autoagents" ]]; then
    cp -f "$src" "${HOME}/.local/bin/maestro-mac-autoagents"
    chmod +x "${HOME}/.local/bin/maestro-mac-autoagents"
  fi
  install_plist
  local target
  target="$(gui_target)"
  launchctl bootout "$target" 2>/dev/null || true
  if ! launchctl bootstrap "gui/$(uid_num)" "$PLIST" 2>/dev/null; then
    # Domain may already have it disabled; try enable + bootout/bootstrap
    launchctl bootout "gui/$(uid_num)" "$PLIST" 2>/dev/null || true
    launchctl bootstrap "gui/$(uid_num)" "$PLIST" || die "launchctl bootstrap gui/$(uid_num) failed — is console user logged into Aqua?"
  fi
  launchctl enable "$target" 2>/dev/null || true
  write_json_result ok install "LaunchAgent installed and bootstrapped into gui/$(uid_num)"
  log "OK — LaunchAgent $(gui_target)"
  log "console_user=$(console_user) ssh_manager=$(session_manager)"
}

cmd_uninstall() {
  require_darwin
  launchctl bootout "$(gui_target)" 2>/dev/null || true
  rm -f "$PLIST"
  write_json_result ok uninstall "LaunchAgent removed"
  log "OK — uninstalled $LABEL"
}

kickstart_intent() {
  local action="$1" target_id="$2"
  ensure_support
  if [[ "$(console_user)" != "$(whoami)" ]]; then
    write_json_result fail "$action" "console user is '$(console_user)', not $(whoami) — GUI session unavailable"
    die "GUI session unavailable (console=$(console_user))"
  fi
  if [[ "$action" == "start" || "$action" == "restart" ]] && auth_blocked_active; then
    write_json_result fail "$action" "auth cooldown active — unlock Keychain in Terminal.app, then retry after ${AUTH_COOLDOWN_SEC}s"
    die "auth blocked (cooldown). Run Terminal unlock, then: maestro-mac-autoagents auth-probe"
  fi
  # Ensure agent loaded
  if ! launchctl print "$(gui_target)" >/dev/null 2>&1; then
    cmd_install
  fi
  printf '{"action":"%s","target":"%s","requested_ts":"%s"}\n' \
    "$action" "$target_id" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$INTENT"
  # Clear previous result stamp so waiter can detect refresh
  rm -f "$RESULT"
  launchctl kickstart -k "$(gui_target)" || die "launchctl kickstart failed"
  # Wait for result (Aqua job). Project stop scripts can be slow (ps/lsof).
  local i
  for i in $(seq 1 300); do
    if [[ -f "$RESULT" ]]; then
      # Ignore stale results from a previous job (ts older than intent request).
      if python3 - "$RESULT" "$INTENT" <<'PY'
import json, sys
res, intent = sys.argv[1], sys.argv[2]
try:
    r = json.load(open(res))
    i = json.load(open(intent))
except Exception:
    raise SystemExit(1)
req = i.get("requested_ts") or ""
ts = r.get("ts") or ""
raise SystemExit(0 if ts >= req else 1)
PY
      then
        cat "$RESULT"
        if grep -q '"ok":true' "$RESULT" 2>/dev/null; then
          return 0
        fi
        return 1
      fi
    fi
    sleep 0.5
  done
  die "timed out waiting for LaunchAgent result (GUI asleep / logout / stuck stop script?)"
}

# ---------- project ops ----------

start_one() {
  local id="$1" root="$2" start="$3" stop="$4" status="$5"
  log "=== start: $id ==="
  cd "$root"
  if [[ -n "$stop" ]]; then
    run_with_deadline 60 "$stop" 2>/dev/null || true
    sleep 1
    rm -f agents/state/locks/agent-loop.lock agents/state/locks/agent-loop.pid 2>/dev/null || true
  fi
  if [[ "$(basename "$start")" == "run-agent-loop.sh" ]]; then
    run_with_deadline 30 "$start" || true
  elif [[ "$(basename "$start")" == "autoagents-loop.sh" ]]; then
    mkdir -p "${root}/.runtime"
    nohup "$start" >>"${root}/.runtime/loop.out" 2>&1 &
    log "started autoagents-loop pid=$!"
  else
    mkdir -p "${root}/agents/state" "${root}/.runtime"
    nohup "$start" >>"${root}/.runtime/agent-loop.out" 2>&1 &
    log "started agent-loop pid=$!"
  fi
  if [[ -n "$status" ]]; then
    run_with_deadline 15 "$status" || true
  fi
}

stop_one() {
  local id="$1" root="$2" start="$3" stop="$4" status="$5"
  log "=== stop: $id ==="
  cd "$root"
  if [[ -n "$stop" ]]; then
    run_with_deadline 60 "$stop" || true
  else
    pkill -f "${root}/agents/agent-loop.sh" 2>/dev/null || true
    pkill -f "${root}/autoagents/autoagents-loop.sh" 2>/dev/null || true
  fi
  rm -f agents/state/locks/agent-loop.lock agents/state/locks/agent-loop.pid 2>/dev/null || true
  if [[ -n "$status" ]]; then
    run_with_deadline 15 "$status" || true
  fi
}

status_one() {
  local id="$1" root="$2" start="$3" stop="$4" status="$5"
  log "=== status: $id ==="
  cd "$root"
  if [[ -n "$status" ]]; then
    "$status" || true
  else
    pgrep -af "${root}/.*(agent-loop|autoagents-loop)" || echo "no matching loop process"
  fi
}

run_action_local() {
  local action="$1" target_id="$2"
  local report_action="$1"
  local work="$1"
  local line id root start stop status
  local count=0

  if [[ "$action" == "start" || "$action" == "restart" ]]; then
    if ! auth_probe_direct; then
      mark_auth_blocked
      write_json_result fail "$report_action" "cursor-agent auth unavailable in Aqua — unlock Keychain in Terminal.app"
      return 1
    fi
    clear_auth_blocked
  fi

  if [[ "$action" == "restart" ]]; then
    while IFS='|' read -r id root start stop status; do
      stop_one "$id" "$root" "$start" "$stop" "$status"
    done < <(resolve_rows "$target_id")
    sleep 1
    work="start"
  fi

  while IFS='|' read -r id root start stop status; do
    case "$work" in
      start) start_one "$id" "$root" "$start" "$stop" "$status" ;;
      stop) stop_one "$id" "$root" "$start" "$stop" "$status" ;;
      status) status_one "$id" "$root" "$start" "$stop" "$status" ;;
      *) die "bad action $work" ;;
    esac
    count=$((count + 1))
  done < <(resolve_rows "$target_id")

  write_json_result ok "$report_action" "completed for target=$target_id count=$count" "\"count\":$count,\"target\":\"$target_id\",\"manager\":\"$(session_manager)\""
  return 0
}

cmd_run_intent() {
  require_darwin
  ensure_support
  [[ -f "$INTENT" ]] || die "no intent at $INTENT"
  local action target
  action="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["action"])' "$INTENT")"
  target="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("target","all"))' "$INTENT")"
  log "run-intent action=$action target=$target manager=$(session_manager)"
  if ! in_aqua; then
    write_json_result fail "$action" "run-intent not in Aqua (manager=$(session_manager))"
    die "run-intent must run inside Aqua LaunchAgent"
  fi
  run_action_local "$action" "$target"
}

dispatch_mutate() {
  local action="$1" target_id="${2:-all}"
  require_darwin
  if in_aqua; then
    run_action_local "$action" "$target_id"
    return $?
  fi
  log "SSH/Background session → routing $action via LaunchAgent $(gui_target)"
  kickstart_intent "$action" "$target_id"
}

cmd_list() {
  require_darwin
  log "=== discovered (SCAN_ROOTS=$SCAN_ROOTS) ==="
  if ! discover_projects | grep -q .; then
    log "(none)"
    return 0
  fi
  printf '%-28s %-8s %s\n' "ID" "STOP?" "ROOT"
  local id root start stop status
  while IFS='|' read -r id root start stop status; do
    printf '%-28s %-8s %s\n' "$id" "$([[ -n "$stop" ]] && echo yes || echo no)" "$root"
  done < <(discover_projects)
}

cmd_doctor() {
  require_darwin
  log "user=$(whoami) uid=$(uid_num) console=$(console_user)"
  log "ssh_or_local_manager=$(session_manager)"
  log "LaunchAgent=$(gui_target)"
  if launchctl print "$(gui_target)" >/dev/null 2>&1; then
    log "LaunchAgent: loaded"
  else
    log "LaunchAgent: NOT loaded (run: maestro-mac-autoagents install)"
  fi
  if auth_blocked_active; then
    log "auth: BLOCKED (cooldown file present)"
  else
    log "auth: no cooldown"
  fi
  log "=== auth-probe ==="
  if cmd_auth_probe; then
    log "auth: OK"
  else
    log "auth: FAIL"
  fi
  [[ -f "$RESULT" ]] && log "last-result: $(cat "$RESULT")"
}

cmd_auth_probe() {
  require_darwin
  if in_aqua; then
    auth_probe_direct
    local ec=$?
    if [[ "$ec" -eq 0 ]]; then
      clear_auth_blocked
      write_json_result ok auth-probe "authenticated"
    else
      mark_auth_blocked
      write_json_result fail auth-probe "not authenticated / keychain unavailable"
    fi
    return "$ec"
  fi
  ensure_support
  if [[ "$(console_user)" != "$(whoami)" ]]; then
    write_json_result fail auth-probe "GUI unavailable (console=$(console_user))"
    die "GUI session unavailable"
  fi
  if ! launchctl print "$(gui_target)" >/dev/null 2>&1; then
    cmd_install
  fi
  printf '{"action":"auth-probe","target":"all","requested_ts":"%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$INTENT"
  rm -f "$RESULT"
  launchctl kickstart -k "$(gui_target)" || die "kickstart failed"
  local i
  for i in $(seq 1 40); do
    if [[ -f "$RESULT" ]]; then
      cat "$RESULT"
      grep -q '"ok":true' "$RESULT" && return 0 || return 1
    fi
    sleep 0.25
  done
  die "auth-probe timed out"
}

# Extend run-intent to support auth-probe
cmd_run_intent_dispatch() {
  require_darwin
  ensure_support
  [[ -f "$INTENT" ]] || die "no intent"
  local action target
  action="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["action"])' "$INTENT")"
  target="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("target","all"))' "$INTENT")"
  log "run-intent action=$action target=$target manager=$(session_manager)"
  if ! in_aqua; then
    write_json_result fail "$action" "not in Aqua"
    exit 1
  fi
  if [[ "$action" == "auth-probe" ]]; then
    if auth_probe_direct; then
      clear_auth_blocked
      write_json_result ok auth-probe "authenticated" "\"manager\":\"Aqua\""
      exit 0
    fi
    mark_auth_blocked
    write_json_result fail auth-probe "not authenticated" "\"manager\":\"Aqua\""
    exit 1
  fi
  run_action_local "$action" "$target"
}

main() {
  require_darwin
  local cmd="${1:-}"
  local arg="${2:-all}"
  case "$cmd" in
    ""|-h|--help|help) usage; exit 0 ;;
    install) cmd_install ;;
    uninstall) cmd_uninstall ;;
    list) cmd_list ;;
    doctor) cmd_doctor ;;
    auth-probe) cmd_auth_probe ;;
    status) run_action_local status "$arg" ;;
    start) dispatch_mutate start "$arg" ;;
    stop) dispatch_mutate stop "$arg" ;;
    restart) dispatch_mutate restart "$arg" ;;
    run-intent) cmd_run_intent_dispatch ;;
    *) usage; die "unknown command: $cmd" ;;
  esac
}

main "$@"
