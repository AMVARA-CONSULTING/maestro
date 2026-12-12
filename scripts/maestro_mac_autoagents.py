#!/usr/bin/env python3
"""Maestro remote control for macOS Autoagents (homemac LaunchAgent / Aqua).

SSH wrapper around ``maestro-mac-autoagents`` on the Mac. Loops run in
``gui/<uid>`` so Cursor Keychain auth works. Does not touch Linux Autoagents.
Never prints or stores macOS passwords / Cursor tokens.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

REMOTE_BIN = os.environ.get(
    "MAESTRO_MAC_AA_REMOTE_BIN",
    "$HOME/.local/bin/maestro-mac-autoagents",
)


def run_ssh(
    ssh_alias: str, remote: str, *, check: bool = True
) -> subprocess.CompletedProcess[str]:
    cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
        ssh_alias,
        remote,
    ]
    return subprocess.run(cmd, text=True, capture_output=True, check=check)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Remote macOS Autoagents control via homemac LaunchAgent"
    )
    parser.add_argument(
        "command",
        choices=[
            "install",
            "uninstall",
            "doctor",
            "list",
            "auth-probe",
            "status",
            "start",
            "stop",
            "restart",
        ],
    )
    parser.add_argument(
        "target",
        nargs="?",
        default="all",
        help="project id or 'all' (default all)",
    )
    parser.add_argument(
        "--ssh",
        default=os.environ.get("MAESTRO_MAC_AA_SSH", "homemac"),
        help="SSH alias (default homemac)",
    )
    args = parser.parse_args()
    ssh_alias = args.ssh

    parts = [REMOTE_BIN, shlex.quote(args.command)]
    if args.command in {"status", "start", "stop", "restart"}:
        parts.append(shlex.quote(args.target))
    remote_cmd = " ".join(parts)

    probe = run_ssh(
        ssh_alias,
        f"test -x {REMOTE_BIN} && echo OK || echo MISSING",
        check=False,
    )
    out = (probe.stdout or "") + (probe.stderr or "")
    if "MISSING" in out:
        local = Path(__file__).resolve().parent / "mac" / "maestro-mac-autoagents.sh"
        if not local.is_file():
            print(f"FAIL: missing {local}", file=sys.stderr)
            return 2
        push = subprocess.run(
            [
                "scp",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=15",
                str(local),
                f"{ssh_alias}:.local/bin/maestro-mac-autoagents",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if push.returncode != 0:
            print(push.stderr or push.stdout, file=sys.stderr)
            return push.returncode
        run_ssh(
            ssh_alias, "chmod +x $HOME/.local/bin/maestro-mac-autoagents", check=False
        )

    result = run_ssh(ssh_alias, remote_cmd, check=False)
    sys.stdout.write(result.stdout or "")
    sys.stderr.write(result.stderr or "")
    return int(result.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
