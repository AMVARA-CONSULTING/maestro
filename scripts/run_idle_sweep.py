#!/usr/bin/env python3
"""Run the persist-thread idle sweep once (REST-only; does not steal the gateway).

Default is dry-run. Pass ``--apply`` to close idle Discord threads and session rows.

Usage::

    cd /root/bots/maestro && .venv/bin/python scripts/run_idle_sweep.py
    cd /root/bots/maestro && .venv/bin/python scripts/run_idle_sweep.py --apply
    cd /root/bots/maestro && .venv/bin/python scripts/run_idle_sweep.py --apply --limit 1
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import discord

from maestro.attachments import purge_thread_attachments
from maestro.outbound import purge_thread_outbound
from maestro.sessions import SessionStore
from maestro.settings import load_settings


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--apply",
        action="store_true",
        help="Actually close idle threads (default: dry-run list only)",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Max threads to close when applying (0 = all idle)",
    )
    p.add_argument(
        "--days",
        type=int,
        default=None,
        help="Override idle days (default: settings thread_idle_ttl_days)",
    )
    return p.parse_args()


async def _close_one(
    client: discord.Client,
    store: SessionStore,
    *,
    thread_id: int,
    days: int,
    state_dir: Path,
) -> str:
    rec = store.get_active(thread_id)
    if rec is None:
        return f"skip {thread_id}: not active"

    channel = None
    try:
        channel = await client.fetch_channel(thread_id)
    except discord.HTTPException as e:
        store.close(thread_id)
        purge_thread_attachments(state_dir, thread_id)
        purge_thread_outbound(state_dir, thread_id)
        return f"closed map {thread_id}: channel missing ({e})"

    if isinstance(channel, discord.Thread):
        try:
            await channel.send(
                f"**Idle TTL** · {days}d with no activity · auto `/thread_end` "
                f"(manual sweep test)…"
            )
        except discord.HTTPException:
            pass
        try:
            await channel.delete(reason="Maestro idle sweep test")
        except discord.HTTPException as e:
            try:
                await channel.edit(archived=True, locked=True)
                store.close(thread_id)
                purge_thread_attachments(state_dir, thread_id)
                purge_thread_outbound(state_dir, thread_id)
                return f"archived {thread_id}: delete failed ({e})"
            except discord.HTTPException as e2:
                return f"fail {thread_id}: delete/archive failed ({e2})"
    else:
        store.close(thread_id)
        purge_thread_attachments(state_dir, thread_id)
        purge_thread_outbound(state_dir, thread_id)
        return f"closed map {thread_id}: not a thread"

    store.close(thread_id)
    purge_thread_attachments(state_dir, thread_id)
    purge_thread_outbound(state_dir, thread_id)
    name = rec.thread_name or rec.project_id
    return f"closed {thread_id}: {name}"


async def _amain(args: argparse.Namespace) -> int:
    settings = load_settings(ROOT)
    days = int(args.days if args.days is not None else (settings.thread_idle_ttl_days or 0))
    if days <= 0:
        print("idle TTL disabled (days<=0); nothing to do")
        return 0

    store = SessionStore(settings.state_dir / "sessions.json")
    now = datetime.now(timezone.utc)
    idle = store.list_idle_active(idle_days=days, now=now)
    idle.sort(key=lambda r: r.activity_timestamp() or now)

    print(f"ttl_days={days} active={len(store.iter_active())} idle={len(idle)}")
    for r in idle:
        sec = r.idle_for(now=now) or 0.0
        print(
            f"  {r.thread_id}  idle_days={sec / 86400:.1f}  "
            f"project={r.project_id}  name={r.thread_name!r}"
        )

    if not args.apply:
        print("dry-run only · pass --apply to close")
        return 0

    targets = idle if args.limit <= 0 else idle[: args.limit]
    if not targets:
        print("no idle targets")
        return 0

    token = (settings.token or "").strip()
    if not token:
        print("DISCORD_TOKEN missing", file=sys.stderr)
        return 2

    intents = discord.Intents.none()
    client = discord.Client(intents=intents)
    await client.login(token)
    try:
        for rec in targets:
            msg = await _close_one(
                client,
                store,
                thread_id=rec.thread_id,
                days=days,
                state_dir=settings.state_dir,
            )
            print(msg)
    finally:
        await client.close()
    print(f"done · closed_attempted={len(targets)}")
    return 0


def main() -> int:
    args = _parse_args()
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
