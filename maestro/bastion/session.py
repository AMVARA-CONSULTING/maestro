"""ForceCommand session entry: lock → ready → notify → stay until SSH ends."""

from __future__ import annotations

import logging
import os
import select
import sys

from maestro.bastion.config import BastionConfig, load_bastion_config
from maestro.bastion.exec_pc import wait_ready
from maestro.bastion.lock import SessionLock
from maestro.bastion.notify import post_connect_notice

logger = logging.getLogger(__name__)


def _hold_until_disconnect() -> None:
    """Stay attached to the SSH session until stdin closes or a signal ends us.

    Closing this process ends the SSH session (ForceCommand). Detached processes
    already started on the PC are not killed by this PoC.
    """
    stdin = sys.stdin
    try:
        fd = stdin.fileno()
    except (AttributeError, OSError):
        while True:
            try:
                line = stdin.readline()
            except (OSError, ValueError):
                break
            if line == "":
                break
        return

    while True:
        try:
            ready, _, _ = select.select([fd], [], [], 60.0)
        except (OSError, ValueError):
            break
        if not ready:
            continue
        try:
            data = os.read(fd, 4096)
        except OSError:
            break
        if data == b"":
            break


def run_session(cfg: BastionConfig | None = None) -> int:
    """Session-scoped entry for sshd ForceCommand."""
    cfg = cfg or load_bastion_config()
    lock = SessionLock(cfg.lock_path)
    if not lock.acquire():
        print(
            "bastion: another PC session already holds the bridge "
            f"(lock {cfg.lock_path}). Only one device at a time.",
            file=sys.stderr,
        )
        return 2

    try:
        print(
            f"bastion: waiting for reverse tunnel on {cfg.listen_endpoint} …",
            flush=True,
        )
        ready = wait_ready(cfg)
        if not ready.ok:
            print(
                f"bastion: readiness failed: {ready.reason}\n"
                f"stdout={ready.stdout!r}\nstderr={ready.stderr!r}",
                file=sys.stderr,
            )
            return 1

        who = (ready.stdout or "").strip()
        print(f"bastion: ready (whoami={who!r}). notifying Discord …", flush=True)
        notice = post_connect_notice(cfg)
        if notice.ok:
            print(
                f"bastion: discord_post ok channel={notice.channel_id} "
                f"message_id={notice.message_id}",
                flush=True,
            )
        elif notice.skipped:
            print(
                f"bastion: discord_post skipped: {notice.reason}",
                file=sys.stderr,
            )
        else:
            print(
                f"bastion: discord_post failed (tunnel stays up): {notice.reason}",
                file=sys.stderr,
            )

        print(
            "bastion: bridge up. Keep this SSH session open. "
            "Exit/Ctrl-D closes the bridge (PC processes already started are not killed).",
            flush=True,
        )
        _hold_until_disconnect()
        print("bastion: session ended; releasing bridge.", flush=True)
        return 0
    finally:
        lock.release()
