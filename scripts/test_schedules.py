#!/usr/bin/env python3
"""Unit checks for Maestro schedules (#8524)."""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.schedules import (
    DONE_TOKEN,
    STOP_TOKEN,
    ScheduleRecord,
    ScheduleStore,
    build_envelope,
    build_thread_prompt,
    compute_next_run,
    create_schedule,
    encode_schedule_job,
    extract_signal_reason,
    how_from_when,
    parse_how,
    parse_interval,
    parse_schedule_job,
    parse_schedule_signals,
    resolve_discord_post_guild_id,
    resolve_script_path,
    until_expired,
)
from maestro.nl_router import parse_router_json_text


def main() -> int:
    assert parse_how("every m:30") == {"kind": "every", "every": "30m"}
    assert parse_how("every 6h")["every"] == "6h"
    assert parse_how("at dow:mon h:9 m:0")["time"] == "09:00"
    assert parse_how("in d:10")["in"] == "10d"
    assert parse_how("on 2026-12-01T09:00:00+00:00")["kind"] == "on"
    assert how_from_when({"kind": "every", "every": "30m"}).startswith("every")

    now = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
    nxt = compute_next_run(
        {"kind": "every", "every": "30m"}, now=now, from_last=now
    )
    assert nxt == datetime(2026, 11, 24, 12, 30, tzinfo=timezone.utc)

    at = compute_next_run({"kind": "at", "time": "09:00"}, now=now)
    assert at.hour == 9 and at > now

    assert parse_interval("1d2h30m").total_seconds() == ((24 + 2) * 3600 + 30 * 60)

    assert parse_schedule_signals(f"x\n{DONE_TOKEN}\nok") == "done"
    assert parse_schedule_signals(f"{STOP_TOKEN}\n{DONE_TOKEN}") == "stop"
    assert parse_schedule_signals("SCHEDULE_DONE in prose") is None
    assert extract_signal_reason(f"{STOP_TOKEN}\nbecause fixed", "stop") == "because fixed"

    job = encode_schedule_job("abc", "hello")
    parsed = parse_schedule_job(job)
    assert parsed == ("abc", "hello")
    assert parse_schedule_job("nope") is None

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        sched_dir = root / "scripts" / "schedules"
        sched_dir.mkdir(parents=True)
        script = sched_dir / "ping.py"
        script.write_text("print('ok')\n", encoding="utf-8")
        got = resolve_script_path(root, "ping.py")
        assert got == script.resolve()
        try:
            resolve_script_path(root, "/tmp/evil.py")
            raise AssertionError("should reject")
        except ValueError:
            pass

        store = ScheduleStore(root / "registry.json")
        rec = ScheduleRecord(
            id="t1",
            name="test",
            enabled=True,
            status="active",
            tz="UTC",
            how="every 30m",
            when={"kind": "every", "every": "30m"},
            action={
                "kind": "thread_prompt",
                "thread_id": "123",
                "prompt": "Check rebuild",
            },
            until={"kind": "signal", "token": DONE_TOKEN, "max_runs": 2},
            last_run_at=None,
            next_run_at=now.isoformat(),
            running_since=None,
            created_by=1,
            created_at=now.isoformat(),
            run_count=0,
        )
        store.upsert(rec)
        assert store.get("t1") is not None
        env = build_envelope(rec)
        assert "bot runtime" in env
        assert "SCHEDULE_STOP" in env
        prompt = build_thread_prompt(rec)
        assert "Check rebuild" in prompt
        assert until_expired(rec) is None
        rec.run_count = 2
        assert until_expired(rec) is not None
        removed = store.remove_for_thread(123)
        assert len(removed) == 1
        assert store.get("t1") is None

        rec2 = create_schedule(
            store,
            name="nl-remind",
            how="at dow:thu h:10 m:0",
            action_kind="discord_post",
            text="Thursday ping",
            created_by=1,
            min_interval_seconds=60,
        )
        assert rec2.id
        assert rec2.when.get("dow") == "thu"

        rec3 = create_schedule(
            store,
            name="other-guild",
            how="in d:3",
            action_kind="discord_post",
            text="This is a test from three days ago.",
            guild_id=687616904088911936,
            created_by=1,
            min_interval_seconds=60,
            allowed_guild_ids=frozenset({788074756044750891, 687616904088911936}),
        )
        assert rec3.action.get("guild_id") == 687616904088911936
        try:
            create_schedule(
                store,
                name="bad-guild",
                how="in d:1",
                action_kind="discord_post",
                text="nope",
                guild_id=1,
                created_by=1,
                allowed_guild_ids=frozenset({788074756044750891}),
            )
            raise AssertionError("should reject unknown guild")
        except ValueError:
            pass

        # CLI-style second store: disk write must be visible after load().
        store_b = ScheduleStore(root / "registry.json")
        assert store_b.get(rec3.id) is not None
        store._items = {}
        store.load()
        assert store.get(rec3.id) is not None

    inv = parse_router_json_text(
        '{"kind":"invoke","command":"schedule_add","args":'
        '{"name":"x","how":"every h:1","action":"discord_post","text":"hi"}}'
    )
    assert getattr(inv, "command", None) == "schedule_add"
    assert inv.args["action"] == "discord_post"  # type: ignore[union-attr]

    homes = frozenset({788074756044750891, 687616904088911936})
    # Explicit wins over source guild.
    assert (
        resolve_discord_post_guild_id(
            explicit=687616904088911936,
            source_guild_id=788074756044750891,
            allowed_guild_ids=homes,
        )
        == 687616904088911936
    )
    # Auto-detect from the guild where the operator asked.
    assert (
        resolve_discord_post_guild_id(
            explicit=None,
            source_guild_id=687616904088911936,
            allowed_guild_ids=homes,
        )
        == 687616904088911936
    )
    # Unknown / non-home guild → no auto fill.
    assert (
        resolve_discord_post_guild_id(
            explicit=None,
            source_guild_id=1,
            allowed_guild_ids=homes,
        )
        is None
    )

    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
