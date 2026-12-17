#!/usr/bin/env python3
"""CLI for Maestro durable schedules (#8524).

Agents and operators use this instead of hand-editing registry.json.

Examples:
  python3 scripts/maestro_schedule.py list
  python3 scripts/maestro_schedule.py add --name remind-thu --how 'at dow:thu h:10 m:0' \\
      --action discord_post --text 'Thursday reminder'
  python3 scripts/maestro_schedule.py add --name journal-hourly --how 'every h:1' \\
      --action thread_prompt --thread-id 1569… --text 'Check journal; SCHEDULE_DONE if done'
  python3 scripts/maestro_schedule.py remove --id sched-abc123
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.schedules import ScheduleStore, create_schedule, resolve_discord_post_guild_id
from maestro.settings import load_settings


def _store() -> ScheduleStore:
    settings = load_settings()
    return ScheduleStore(settings.state_dir / "schedules" / "registry.json")


def cmd_list(_: argparse.Namespace) -> int:
    store = _store()
    rows = store.list()
    if not rows:
        print("(empty)")
        return 0
    for r in rows:
        print(
            f"{r.id}\t{r.status}\t{r.how}\t{r.action.get('kind')}\t"
            f"next={r.next_run_at}\t{r.name}"
        )
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    settings = load_settings()
    store = ScheduleStore(settings.state_dir / "schedules" / "registry.json")
    env_gid: int | None = None
    raw_env = (os.environ.get("MAESTRO_DISCORD_GUILD_ID") or "").strip()
    if raw_env:
        try:
            env_gid = int(raw_env)
        except ValueError:
            print(
                f"error: bad MAESTRO_DISCORD_GUILD_ID={raw_env!r}",
                file=sys.stderr,
            )
            return 1
    guild_id = resolve_discord_post_guild_id(
        explicit=args.guild_id,
        source_guild_id=env_gid,
        allowed_guild_ids=frozenset(settings.guild_ids),
    )
    try:
        rec = create_schedule(
            store,
            name=args.name,
            how=args.how,
            action_kind=args.action,
            text=args.text or "",
            thread_id=args.thread_id or "",
            issue_id=args.issue_id,
            script=args.script or "",
            guild_id=guild_id,
            max_runs=args.max_runs,
            after=args.after or "",
            created_by=int(args.created_by or 0),
            repo_root=settings.repo_root,
            min_interval_seconds=settings.schedules_min_interval_seconds,
            allowed_guild_ids=frozenset(settings.guild_ids),
        )
    except Exception as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    payload = {
        "id": rec.id,
        "how": rec.how,
        "action": rec.action.get("kind"),
        "next_run_at": rec.next_run_at,
        "name": rec.name,
    }
    if rec.action.get("guild_id"):
        payload["guild_id"] = rec.action.get("guild_id")
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    store = _store()
    rec = store.remove(args.id.strip())
    if rec is None:
        print(f"error: unknown id {args.id!r}", file=sys.stderr)
        return 1
    store.append_run(
        schedule_id=rec.id, trigger="manual", outcome="deleted", detail="cli remove"
    )
    print(json.dumps({"removed": rec.id}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Maestro schedules CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List schedules")
    p_list.set_defaults(func=cmd_list)

    p_add = sub.add_parser("add", help="Add a schedule")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--how", required=True, help="every m:30 | at dow:thu h:10 m:0 | …")
    p_add.add_argument(
        "--action",
        required=True,
        choices=["discord_post", "redmine_note", "script", "thread_prompt"],
    )
    p_add.add_argument("--text", default="")
    p_add.add_argument("--thread-id", default="")
    p_add.add_argument("--issue-id", type=int, default=None)
    p_add.add_argument("--script", default="")
    p_add.add_argument(
        "--guild-id",
        type=int,
        default=None,
        help=(
            "Home guild for discord_post. Default: MAESTRO_DISCORD_GUILD_ID env, "
            "else primary home. Prefer the Discord guild where the operator asked."
        ),
    )
    p_add.add_argument("--max-runs", type=int, default=None)
    p_add.add_argument("--after", default="")
    p_add.add_argument("--created-by", type=int, default=0)
    p_add.set_defaults(func=cmd_add)

    p_rm = sub.add_parser("remove", help="Remove by id")
    p_rm.add_argument("--id", required=True)
    p_rm.set_defaults(func=cmd_remove)

    args = p.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
