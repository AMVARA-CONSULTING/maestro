#!/usr/bin/env bash
# Global macOS helper: unlock the login keychain so cursor-agent works for ANY
# local project (Helio, Moon, VEGA, future). Default = unlock only — does NOT
# start/stop agent loops.
#
# Run in Terminal.app on the Mac (GUI login session), not over plain SSH:
#   ./mac-unlock-keychain-and-loops.sh          # unlock + probe (default)
#   ./mac-unlock-keychain-and-loops.sh unlock
#
# Optional loop helpers (explicit only; never the default):
#   ./mac-unlock-keychain-and-loops.sh list
#   ./mac-unlock-keychain-and-loops.sh start <id|all>
#   ./mac-unlock-keychain-and-loops.sh stop  <id|all>
#   ./mac-unlock-keychain-and-loops.sh status [id|all]
#
# Linux fleet autoagents (amvara*, lu-zero, …) do NOT use this script —
# they have no login keychain. Start those via ssh + that project's loop.
set -euo pipefail

export PATH="${HOME}/.local/bin:/opt/homebrew/bin:/usr/local/bin:${PATH}"

KEYCHAIN="${HELIO_KEYCHAIN:-${HOME}/Library/Keychains/login.keychain-db}"
# Colon-separated roots to scan (override if repos live elsewhere).
SCAN_ROOTS="${AGENT_LOOP_SCAN_ROOTS:-${HOME}/Repos}"
# Max depth under each root (Repos/<project>/scripts/… ≈ depth 3–4).
SCAN_DEPTH="${AGENT_LOOP_SCAN_DEPTH:-4}"

usage() {
  cat <<'EOF'
Usage: mac-unlock-keychain-and-loops.sh [command] [project|all]

Default (no args): unlock login keychain + probe cursor-agent.
Does NOT start any agent loop.

Commands:
  unlock            Unlock login keychain + probe cursor-agent (same as default)
  list              Discover projects with an agent loop (no unlock)
  start <id|all>    Unlock, then start loop(s) — explicit only
  stop  <id|all>    Stop loop(s) when a stop script exists
  status [id|all]   Show status (default: all discovered)
  help              This text

Project id = directory basename under a scan root (e.g. helio-3-the-lab).

Env:
  AGENT_LOOP_SCAN_ROOTS   colon-separated roots (default: ~/Repos)
  AGENT_LOOP_SCAN_DEPTH   find -maxdepth (default: 4)
  HELIO_KEYCHAIN          keychain path (default: ~/Library/Keychains/login.keychain-db)
EOF
}

die() { echo "FAIL: $*" >&2; exit 1; }

require_darwin() {
  [[ "$(uname -s)" == "Darwin" ]] || die "this script is for macOS only (got $(uname -s))"
}

unlock_keychain() {
  echo "=== unlock login keychain (may prompt for Mac password) ==="
  [[ -f "$KEYCHAIN" ]] || die "keychain not found: $KEYCHAIN"
  security unlock-keychain "$KEYCHAIN"
}

probe_cursor_agent() {
  echo "=== probe cursor-agent auth (status, not --version) ==="
  command -v cursor-agent >/dev/null || die "cursor-agent not on PATH"
  local out
  out="$(cursor-agent status 2>&1)" || true
  echo "$out" | sed -E 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+/<email>/g' | head -5
  if ! echo "$out" | grep -qiE 'logged in|authenticated'; then
    die "cursor-agent not authenticated — unlock Keychain here, or use: maestro-mac-autoagents auth-probe"
  fi
  echo "For Autoagents start/stop from Maestro/SSH use: maestro-mac-autoagents (LaunchAgent gui/<uid>)"
}

# Repo root from a known loop entrypoint path.
repo_root_from_entry() {
  local entry="$1" base dir
  base="$(basename "$entry")"
  dir="$(dirname "$entry")"
  case "$base" in
    run-agent-loop.sh)
      # <repo>/scripts/run-agent-loop.sh
      dirname "$dir"
      ;;
    agent-loop.sh|autoagents-loop.sh|*-agent-loop.sh|*-cursor-loop.sh)
      # <repo>/agents/… or <repo>/autoagents/… or <repo>/source/autoagents/…
      case "$(basename "$dir")" in
        agents|autoagents) dirname "$dir" ;;
        *)
          # e.g. …/source/autoagents → climb one more if parent is source
          if [[ "$(basename "$(dirname "$dir")")" == "source" && "$(basename "$dir")" == "autoagents" ]]; then
            dirname "$(dirname "$dir")"
          else
            dirname "$dir"
          fi
          ;;
      esac
      ;;
    *)
      dirname "$dir"
      ;;
  esac
}

# Print lines: id|root|start|stop|status
discover_projects() {
  local scan_root entry start stop status id root
  local -a roots
  IFS=':' read -r -a roots <<<"$SCAN_ROOTS"
  for scan_root in "${roots[@]}"; do
    [[ -n "$scan_root" && -d "$scan_root" ]] || continue
    while IFS= read -r -d '' entry; do
      root="$(repo_root_from_entry "$entry")"
      id="$(basename "$root")"
      # Prefer Helio-style launcher when both exist.
      if [[ "$(basename "$entry")" != "run-agent-loop.sh" && -x "${root}/scripts/run-agent-loop.sh" ]]; then
        continue
      fi
      if [[ "$(basename "$entry")" == "run-agent-loop.sh" ]]; then
        start="$entry"
      else
        start="$entry"
      fi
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
  local want="${1:-all}"
  local found=0
  local line id
  while IFS= read -r line; do
    [[ -n "$line" ]] || continue
    id="${line%%|*}"
    if [[ "$want" == "all" || "$want" == "$id" ]]; then
      printf '%s\n' "$line"
      found=1
    fi
  done < <(discover_projects)
  [[ "$found" -eq 1 ]] || die "no matching project '$want' under SCAN_ROOTS=$SCAN_ROOTS (try: list)"
}

cmd_list() {
  local line id root start stop status
  echo "=== discovered agent loops (SCAN_ROOTS=$SCAN_ROOTS) ==="
  if ! discover_projects | grep -q .; then
    echo "(none)"
    return 0
  fi
  printf '%-28s %-10s %s\n' "ID" "STOP?" "ROOT"
  while IFS='|' read -r id root start stop status; do
    printf '%-28s %-10s %s\n' "$id" "$([[ -n "$stop" ]] && echo yes || echo no)" "$root"
  done < <(discover_projects)
}

start_one() {
  local id="$1" root="$2" start="$3" stop="$4" status="$5"
  echo "=== start: $id ==="
  echo "root=$root"
  echo "start=$start"
  cd "$root"
  # Clear stale Helio-style lock if stop exists (best-effort).
  if [[ -n "$stop" ]]; then
    "$stop" 2>/dev/null || true
    sleep 1
    rm -f agents/state/locks/agent-loop.lock 2>/dev/null || true
  fi
  if [[ "$(basename "$start")" == "run-agent-loop.sh" ]]; then
    "$start"
  elif [[ "$(basename "$start")" == "autoagents-loop.sh" ]]; then
    mkdir -p "${root}/.runtime"
    nohup "$start" >>"${root}/.runtime/loop.out" 2>&1 &
    echo "started autoagents-loop pid=$! (log .runtime/loop.out)"
  else
    # Bare agents/agent-loop.sh is a foreground infinite loop — daemonize.
    mkdir -p "${root}/agents/state" "${root}/.runtime"
    nohup "$start" >>"${root}/.runtime/agent-loop.out" 2>&1 &
    echo "started agent-loop pid=$! (log .runtime/agent-loop.out)"
  fi
  if [[ -n "$status" ]]; then
    "$status" || true
  else
    pgrep -af "${id}.*(agent-loop|autoagents-loop)" || true
  fi
}

stop_one() {
  local id="$1" root="$2" start="$3" stop="$4" status="$5"
  echo "=== stop: $id ==="
  cd "$root"
  if [[ -n "$stop" ]]; then
    "$stop"
  else
    echo "WARN: no stop-agent-loop.sh — best-effort pkill for this repo's agent-loop" >&2
    pkill -f "${root}/agents/agent-loop.sh" 2>/dev/null || true
    pkill -f "${root}/autoagents/autoagents-loop.sh" 2>/dev/null || true
  fi
  if [[ -n "$status" ]]; then
    "$status" || true
  fi
}

status_one() {
  local id="$1" root="$2" start="$3" stop="$4" status="$5"
  echo "=== status: $id ==="
  cd "$root"
  if [[ -n "$status" ]]; then
    "$status" || true
  else
    if pgrep -af "${root}/.*(agent-loop|autoagents-loop|run-agent-loop)" >/dev/null 2>&1; then
      pgrep -af "${root}/.*(agent-loop|autoagents-loop|run-agent-loop)" || true
    else
      echo "no matching loop process found"
    fi
  fi
}

do_unlock() {
  unlock_keychain
  probe_cursor_agent
  echo "OK — keychain unlocked for this Terminal session (no loops started)."
}

main() {
  require_darwin
  local cmd="${1:-unlock}"
  local arg="${2:-all}"
  case "$cmd" in
    -h|--help|help) usage; exit 0 ;;
    ""|unlock) do_unlock ;;
    list) cmd_list ;;
    start)
      unlock_keychain
      probe_cursor_agent
      local line id root start stop status
      while IFS='|' read -r id root start stop status; do
        start_one "$id" "$root" "$start" "$stop" "$status"
      done < <(resolve_rows "$arg")
      echo "OK — loop start requested (session inherits unlocked keychain)."
      ;;
    stop)
      local line id root start stop status
      while IFS='|' read -r id root start stop status; do
        stop_one "$id" "$root" "$start" "$stop" "$status"
      done < <(resolve_rows "$arg")
      ;;
    status)
      local line id root start stop status
      while IFS='|' read -r id root start stop status; do
        status_one "$id" "$root" "$start" "$stop" "$status"
      done < <(resolve_rows "$arg")
      ;;
    *)
      usage
      die "unknown command: $cmd"
      ;;
  esac
}

main "$@"
