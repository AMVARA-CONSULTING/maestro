"""Unit checks for VEMA session/project DTOs (FEAT 3001)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.catalog import (  # noqa: E402
    CatalogIndex,
    HostCatalog,
    ProjectEntry,
)
from maestro.sessions import SessionRecord, SessionStore  # noqa: E402
from maestro.vema.session_query import (  # noqa: E402
    list_projects_dto,
    list_sessions_for_operator,
    opaque_session_ref,
    resolve_thread_id_from_ref,
    session_to_dto,
)


def _rec(
    thread_id: int,
    *,
    owner_id: int = 1,
    project_id: str = "maestro",
    host: str = "lu-zero",
    status: str = "active",
    thread_name: str = "test",
) -> SessionRecord:
    return SessionRecord(
        thread_id=thread_id,
        cursor_chat_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        workspace="/tmp",
        project_id=project_id,
        host=host,
        owner_id=owner_id,
        parent_channel_id=1,
        anchor_message_id=1,
        status=status,
        created_at="2026-12-01T00:00:00+00:00",
        last_activity_at="2026-12-01T00:00:00+00:00",
        thread_name=thread_name,
    )


class SessionQueryTests(unittest.TestCase):
    def test_owner_filter_hard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "sessions.json")
            store.upsert(_rec(10, owner_id=1, project_id="maestro"))
            store.upsert(_rec(11, owner_id=2, project_id="maestro"))
            store.upsert(_rec(12, owner_id=1, project_id="redmine", host="amvara3"))
            rows = list_sessions_for_operator(store, owner_id=1)
            ids = {r.ref for r in rows}
            self.assertEqual(len(rows), 2)
            other = opaque_session_ref(store.get(11))  # type: ignore[arg-type]
            self.assertNotIn(other, ids)

    def test_project_and_host_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "sessions.json")
            store.upsert(_rec(20, owner_id=1, project_id="maestro", host="lu-zero"))
            store.upsert(_rec(21, owner_id=1, project_id="redmine", host="amvara3"))
            rows = list_sessions_for_operator(
                store, owner_id=1, project_id="redmine", host="amvara3"
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].project_id, "redmine")

    def test_dto_hides_cursor_chat_id(self) -> None:
        rec = _rec(30)
        dto = session_to_dto(rec, busy=True, queue_len=2)
        raw = dto.to_dict()
        self.assertNotIn("cursor_chat_id", raw)
        self.assertTrue(raw["ref"].startswith("vs_"))
        self.assertTrue(raw["busy"])
        self.assertEqual(raw["queue_len"], 2)

    def test_resolve_ref_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "sessions.json")
            rec = _rec(40)
            store.upsert(rec)
            ref = opaque_session_ref(rec)
            self.assertEqual(resolve_thread_id_from_ref(store, ref), 40)

    def test_catalog_sanitized(self) -> None:
        proj = ProjectEntry(
            id="maestro",
            host="lu-zero",
            kind="bot",
            path=Path("/root/bots/maestro"),
            summary="Maestro bot",
            context_rel="CONTEXT.md",
            aliases=("maestro-bot",),
            active=True,
            ssh_alias="",
        )
        catalog = CatalogIndex(
            local_host="lu-zero",
            hosts={
                "lu-zero": HostCatalog(
                    host="lu-zero",
                    description="local",
                    ssh_alias="",
                    projects=(proj,),
                )
            },
        )
        rows = list_projects_dto(catalog)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].id, "maestro")
        self.assertEqual(rows[0].name, "Maestro bot")
        self.assertNotIn("redmine_doc_issue_id", rows[0].to_dict())


if __name__ == "__main__":
    unittest.main()
