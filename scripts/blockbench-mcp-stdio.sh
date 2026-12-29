#!/usr/bin/env bash
# Headless Blockbench MCP over SSH to PC Home Ubuntu.
# Used by ~/.cursor/mcp.json so lu-zero cursor-agent / Maestro /ca can call tools.
# The MCP process, files, and GPU renders stay on the home PC.
set -euo pipefail

REMOTE_SCRIPT="${BLOCKBENCH_MCP_STDIO:-/home/luipy/outils/blockbench-mcp/bin/bbmodel-mcp.sh}"
SSH_HOST="${BLOCKBENCH_MCP_SSH:-home}"

# -T: no pty (keeps MCP stdio clean). LogLevel=ERROR: no banner noise on stdout.
exec ssh -T \
  -o BatchMode=yes \
  -o ConnectTimeout=15 \
  -o LogLevel=ERROR \
  "$SSH_HOST" \
  "$REMOTE_SCRIPT"
