"""CLI: ``python3 -m maestro.bastion <command>``.

Commands:
  session   ForceCommand entry (lock → ready → discord_post → hold)
  status    Probe tunnel + whoami
  exec      Run a command on the PC through the tunnel
  notify-test  Post connect message if destination authorized (no tunnel)
  pubkey    Print Maestro→PC public key (create identity if needed)
"""

from __future__ import annotations

import argparse
import json
import sys

from dotenv import load_dotenv

from maestro.bastion.config import ensure_identity, load_bastion_config
from maestro.bastion.exec_pc import exec_on_pc, status_pc
from maestro.bastion.notify import post_connect_notice
from maestro.bastion.session import run_session
from maestro.settings import load_settings


def _cfg():
    root = load_settings().repo_root
    load_dotenv(root / ".env")
    return load_bastion_config()


def cmd_session(_: argparse.Namespace) -> int:
    return run_session(_cfg())


def cmd_status(_: argparse.Namespace) -> int:
    cfg = _cfg()
    info = status_pc(cfg)
    print(json.dumps(info, indent=2, sort_keys=True))
    return 0 if info.get("ready") else 1


def cmd_exec(args: argparse.Namespace) -> int:
    cfg = _cfg()
    remote = list(args.command or [])
    if not remote:
        print("usage: python3 -m maestro.bastion exec -- <command>…", file=sys.stderr)
        return 2
    result = exec_on_pc(cfg, remote)
    if result.stdout:
        sys.stdout.write(result.stdout)
        if not result.stdout.endswith("\n"):
            sys.stdout.write("\n")
    if result.stderr:
        sys.stderr.write(result.stderr)
        if not result.stderr.endswith("\n"):
            sys.stderr.write("\n")
    if not result.ok and result.reason:
        print(f"bastion exec: {result.reason}", file=sys.stderr)
    return int(result.exit_code)


def cmd_notify_test(_: argparse.Namespace) -> int:
    cfg = _cfg()
    notice = post_connect_notice(cfg)
    print(
        json.dumps(
            {
                "ok": notice.ok,
                "skipped": notice.skipped,
                "reason": notice.reason,
                "channel_id": notice.channel_id,
                "message_id": notice.message_id,
            },
            indent=2,
            sort_keys=True,
        )
    )
    if notice.skipped:
        return 3
    return 0 if notice.ok else 1


def cmd_pubkey(_: argparse.Namespace) -> int:
    cfg = _cfg()
    ensure_identity(cfg)
    print(cfg.identity_pub_path.read_text(encoding="utf-8").strip())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m maestro.bastion",
        description="Maestro bastion PoC (reverse SSH bridge)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_session = sub.add_parser("session", help="ForceCommand session entry")
    p_session.set_defaults(func=cmd_session)

    p_status = sub.add_parser("status", help="Tunnel + whoami probe")
    p_status.set_defaults(func=cmd_status)

    p_exec = sub.add_parser("exec", help="Run command on connected PC")
    p_exec.add_argument("command", nargs=argparse.REMAINDER, help="Remote argv after --")
    p_exec.set_defaults(func=cmd_exec)

    p_notify = sub.add_parser(
        "notify-test", help="Post fixed connect message to authorized home"
    )
    p_notify.set_defaults(func=cmd_notify_test)

    p_pub = sub.add_parser("pubkey", help="Show/create Maestro→PC public key")
    p_pub.set_defaults(func=cmd_pubkey)

    args = parser.parse_args(argv)
    # Drop leading -- from exec remainder
    if args.cmd == "exec" and args.command and args.command[0] == "--":
        args.command = args.command[1:]
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
