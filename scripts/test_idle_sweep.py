#!/usr/bin/env python3
"""Unit checks for persist-thread idle activity + daily sweep selection."""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.sessions import (  # noqa: E402
    SessionRecord,
    SessionStore,
    parse_session_timestamp,
)


def _rec(
    thread_id: int,
    *,
    created_at: str,
    last_activity_at: str = "",
    status: str = "active",
) -> SessionRecord:
    return SessionRecord(
        thread_id=thread_id,
        cursor_chat_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        workspace="/tmp",
        project_id="maestro",
        host="lu-zero",
        owner_id=1,
        parent_channel_id=1,
        anchor_message_id=1,
        status=status,
        created_at=created_at,
        last_activity_at=last_activity_at or created_at,
    )


def main() -> int:
    now = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)
    old = (now - timedelta(days=10)).isoformat()
    fresh = (now - timedelta(days=2)).isoformat()

    assert parse_session_timestamp(old) is not None
    assert parse_session_timestamp("not-a-date") is None

    with tempfile.TemporaryDirectory() as tmp:
        store = SessionStore(Path(tmp) / "sessions.json")
        store.upsert(_rec(1, created_at=old))
        store.upsert(_rec(2, created_at=old, last_activity_at=fresh))
        store.upsert(_rec(3, created_at=old, status="closed"))
        # Legacy row without last_activity_at falls back to created_at.
        legacy = _rec(4, created_at=old, last_activity_at="")
        legacy.last_activity_at = ""
        store.upsert(legacy)
        loaded = SessionRecord.from_dict(
            {
                "thread_id": 5,
                "cursor_chat_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "workspace": "/tmp",
                "project_id": "maestro",
                "host": "lu-zero",
                "owner_id": 1,
                "parent_channel_id": 1,
                "anchor_message_id": 1,
                "status": "active",
                "created_at": old,
            }
        )
        assert loaded.last_activity_at == old
        store.upsert(loaded)

        idle = store.list_idle_active(idle_days=7, now=now)
        ids = sorted(r.thread_id for r in idle)
        assert ids == [1, 4, 5], ids

        touched = store.touch_activity(1)
        assert touched is not None
        idle2 = store.list_idle_active(idle_days=7, now=now)
        assert 1 not in {r.thread_id for r in idle2}

        assert store.list_idle_active(idle_days=0, now=now) == []

        # Perpetual threads are never selected for idle TTL.
        store.upsert(_rec(6, created_at=old))
        toggled = store.toggle_perpetual(6)
        assert toggled is not None and toggled.perpetual is True
        idle3 = store.list_idle_active(idle_days=7, now=now)
        assert 6 not in {r.thread_id for r in idle3}
        loaded_p = SessionRecord.from_dict(
            {
                "thread_id": 7,
                "cursor_chat_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "workspace": "/tmp",
                "project_id": "maestro",
                "host": "lu-zero",
                "owner_id": 1,
                "parent_channel_id": 1,
                "anchor_message_id": 1,
                "status": "active",
                "created_at": old,
                "perpetual": True,
            }
        )
        assert loaded_p.perpetual is True
        store.upsert(loaded_p)
        assert 7 not in {
            r.thread_id for r in store.list_idle_active(idle_days=7, now=now)
        }
        store.toggle_perpetual(6)
        assert store.get(6) is not None and store.get(6).perpetual is False

    print("OK idle_sweep")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
