#!/usr/bin/env python3
"""Run the persist-thread idle sweep once (REST-only; does not steal the gateway).

Production path matches the live bot: ``/doc_and_thread_end`` (doc resume, then
``/thread_end`` clean:Yes). Stops the whole apply loop if Cursor is out of quota.

Legacy ``--mode yes|super|ultra`` still force-closes without the doc resume
(manual tests only).

Usage::

    cd /root/bots/maestro && .venv/bin/python scripts/run_idle_sweep.py
    cd /root/bots/maestro && .venv/bin/python scripts/run_idle_sweep.py --apply
    cd /root/bots/maestro && .venv/bin/python scripts/run_idle_sweep.py --apply --limit 1
    cd /root/bots/maestro && .venv/bin/python scripts/run_idle_sweep.py --apply --mode super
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

from maestro.bot import (  # noqa: E402
    MaestroBot,
    _THREAD_END_CLEAN_NO,
    _THREAD_END_CLEAN_SUPER,
    _THREAD_END_CLEAN_ULTRA,
    _THREAD_END_CLEAN_YES,
    normalize_thread_end_clean,
)
from maestro.settings import load_settings  # noqa: E402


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
    p.add_argument(
        "--mode",
        choices=("doc", "no", "yes", "super", "ultra"),
        default="doc",
        help=(
            "doc=/doc_and_thread_end (default, production). "
            "Legacy force-close without doc: no|yes|super|ultra "
            "(same as /thread_end clean)."
        ),
    )
    return p.parse_args()


async def _close_one_legacy(
    bot: MaestroBot,
    *,
    thread_id: int,
    days: int,
    mode: str,
) -> str:
    rec = bot.sessions.get_active(thread_id)
    if rec is None:
        return f"skip {thread_id}: not active"
    name = rec.thread_name or rec.project_id
    parent_id = rec.parent_channel_id

    if mode == _THREAD_END_CLEAN_ULTRA:
        channel = bot.get_channel(thread_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(thread_id)
            except Exception:
                channel = None
        if channel is not None:
            try:
                await channel.send(
                    f"**Idle TTL** · {days}d with no activity · "
                    "legacy `/thread_end`…"
                )
            except Exception:
                pass
        await bot.end_persist_thread(
            thread_id,
            notify_channel=None,
            summarize=False,
            post_redmine=False,
            use_llm=False,
            close_label="Session closed (idle TTL)",
        )
        return f"closed silent {thread_id}: {name} (parent={parent_id})"

    channel = bot.get_channel(thread_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(thread_id)
        except Exception:
            channel = None
    if channel is not None:
        try:
            await channel.send(
                f"**Idle TTL** · {days}d with no activity · "
                "legacy `/thread_end`…"
            )
        except Exception:
            pass
    await bot.end_persist_thread(
        thread_id,
        notify_channel=None,
        summarize=True,
        post_redmine=mode == _THREAD_END_CLEAN_NO,
        use_llm=mode in {_THREAD_END_CLEAN_NO, _THREAD_END_CLEAN_YES},
        close_label="Session closed (idle TTL)",
    )

    still = bot.sessions.get_active(thread_id)
    if still is not None:
        return f"fail {thread_id}: still active after close"
    return (
        f"closed {thread_id}: {name} · parent={parent_id} · "
        f"mode={mode} (legacy force-close)"
    )


async def _amain(args: argparse.Namespace) -> int:
    settings = load_settings(ROOT)
    days = int(args.days if args.days is not None else (settings.thread_idle_ttl_days or 0))
    if days <= 0:
        print("idle TTL disabled (days<=0); nothing to do")
        return 0

    use_doc = args.mode == "doc"
    mode = "doc" if use_doc else normalize_thread_end_clean(args.mode)
    bot = MaestroBot(settings)
    now = datetime.now(timezone.utc)
    idle = bot.sessions.list_idle_active(idle_days=days, now=now)
    idle.sort(key=lambda r: r.activity_timestamp() or now)

    print(
        f"ttl_days={days} mode={mode} active={len(list(bot.sessions.iter_active()))} "
        f"idle={len(idle)}"
    )
    for r in idle:
        sec = r.idle_for(now=now) or 0.0
        print(
            f"  {r.thread_id}  idle_days={sec / 86400:.1f}  "
            f"project={r.project_id}  parent={r.parent_channel_id}  "
            f"name={r.thread_name!r}"
        )

    if not args.apply:
        print(
            "dry-run only · pass --apply to close "
            "(default path: /doc_and_thread_end)"
        )
        return 0

    targets = idle if args.limit <= 0 else idle[: args.limit]
    if not targets:
        print("no idle targets")
        return 0

    token = (settings.token or "").strip()
    if not token:
        print("DISCORD_TOKEN missing", file=sys.stderr)
        return 2

    # REST login only — do not connect() / start(), so the live bot keeps the gateway.
    await bot.login(token)
    aborted_quota = False
    try:
        for rec in targets:
            try:
                if use_doc:
                    outcome = await bot._close_idle_thread(
                        rec.thread_id, days=days
                    )
                    if outcome == "quota":
                        msg = (
                            f"quota {rec.thread_id}: Cursor out of quota — "
                            "sweep aborted"
                        )
                        aborted_quota = True
                    else:
                        msg = f"{outcome} {rec.thread_id}"
                else:
                    msg = await _close_one_legacy(
                        bot,
                        thread_id=rec.thread_id,
                        days=days,
                        mode=mode,
                    )
            except Exception as e:
                msg = f"error {rec.thread_id}: {e}"
            print(msg)
            if aborted_quota:
                break
    finally:
        await bot.close()
    print(
        f"done · attempted={len(targets)} · mode={mode}"
        f"{' · ABORTED_QUOTA' if aborted_quota else ''}"
    )
    return 3 if aborted_quota else 0


def main() -> None:
    args = _parse_args()
    raise SystemExit(asyncio.run(_amain(args)))


if __name__ == "__main__":
    main()
