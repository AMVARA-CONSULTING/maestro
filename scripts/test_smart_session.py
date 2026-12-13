#!/usr/bin/env python3
"""Unit checks for session_summary + smart_session preselection."""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.session_summary import (  # noqa: E402
    SessionSummary,
    extract_and_strip_session_summary,
    merge_session_summary,
)
from maestro.sessions import SessionRecord, SessionStore  # noqa: E402
from maestro.smart_session import (  # noqa: E402
    heuristic_decision,
    rank_session_candidates,
)


def _rec(
    thread_id: int,
    *,
    purpose: str = "",
    focus: str = "",
    keywords: list[str] | None = None,
    project_id: str = "helio3",
    owner_id: int = 42,
    last_activity_at: str = "",
) -> SessionRecord:
    now = datetime.now(timezone.utc).isoformat()
    summary = None
    if purpose:
        summary = SessionSummary(
            purpose=purpose,
            current_focus=focus or purpose,
            keywords=list(keywords or []),
            updated_at=now,
        )
    return SessionRecord(
        thread_id=thread_id,
        cursor_chat_id=f"aaaaaaaa-bbbb-cccc-dddd-{thread_id:012d}",
        workspace="/tmp",
        project_id=project_id,
        host="lu-zero",
        owner_id=owner_id,
        parent_channel_id=1,
        anchor_message_id=1,
        status="active",
        created_at=last_activity_at or now,
        last_activity_at=last_activity_at or now,
        session_summary=summary,
    )


def main() -> int:
    body = (
        "User answer here.\n\n"
        "<<<MAESTRO_SESSION_SUMMARY>>>\n"
        '{"purpose":"Optimize Helio-3 Android particle FPS.",'
        '"current_focus":"Profile fission particle batching.",'
        '"keywords":["helio-3","android","particles","fps"]}\n'
        "<<<END_MAESTRO_SESSION_SUMMARY>>>\n"
    )
    cleaned, summary = extract_and_strip_session_summary(body)
    assert "User answer here." in cleaned
    assert "MAESTRO_SESSION_SUMMARY" not in cleaned
    assert summary is not None and summary.has_purpose
    assert "particle" in summary.purpose.casefold()

    bad = extract_and_strip_session_summary(
        "hi\n<<<MAESTRO_SESSION_SUMMARY>>>\n{not-json}\n<<<END_MAESTRO_SESSION_SUMMARY>>>"
    )
    assert bad[1] is None

    assert SessionSummary.from_dict({"purpose": ""}) is None
    assert SessionSummary.from_dict("x") is None

    merged = merge_session_summary(
        SessionSummary(purpose="A", current_focus="old", keywords=["a"]),
        SessionSummary(purpose="B", current_focus="new", keywords=["b"]),
        allow_purpose_change=False,
    )
    assert merged.purpose == "A"
    assert merged.current_focus == "new"

    with tempfile.TemporaryDirectory() as tmp:
        store = SessionStore(Path(tmp) / "sessions.json")
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        store.upsert(
            _rec(
                1,
                purpose="Develop Helio-3 Android performance.",
                focus="Reduce particle overhead",
                keywords=["helio-3", "android", "particles"],
                last_activity_at=old,
            )
        )
        store.upsert(
            _rec(
                2,
                purpose="Implement Minecraft Fabric drill logistics.",
                focus="Item pipes",
                keywords=["minecraft", "fabric", "drills"],
            )
        )
        store.upsert(_rec(3, purpose="", project_id="helio3"))  # legacy
        other = _rec(9, purpose="Secret other user", owner_id=99)
        store.upsert(other)

        cands = rank_session_candidates(
            store,
            owner_id=42,
            request_text="Continue Helio-3 Android particle FPS work",
            project_id="helio3",
            max_candidates=5,
        )
        assert cands, "expected candidates"
        assert all(c.thread_id != 9 for c in cands)
        assert cands[0].thread_id == 1, [c.thread_id for c in cands]

        decision = heuristic_decision(
            cands, request_text="Continue Helio-3 Android particle FPS work"
        )
        assert decision.decision in {"resume", "clarify", "create"}

        # Persist round-trip
        loaded = store.get(1)
        assert loaded is not None and loaded.session_summary is not None
        store.update_session_summary(
            1,
            SessionSummary(
                purpose="Develop Helio-3 Android performance.",
                current_focus="New focus batching",
                keywords=["helio-3", "android"],
            ),
        )
        again = SessionStore(Path(tmp) / "sessions.json").get(1)
        assert again is not None
        assert again.session_summary is not None
        assert again.session_summary.current_focus.startswith("New focus")

        found = store.find_by_chat_id(loaded.cursor_chat_id)
        assert found is not None and found.thread_id == 1

    print("OK smart_session")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
