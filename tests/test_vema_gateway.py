"""Unit checks for VEMA RequestGateway query/work (FEAT 3002/3004)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.catalog import CatalogIndex, HostCatalog, ProjectEntry  # noqa: E402
from maestro.sessions import SessionRecord, SessionStore  # noqa: E402
from maestro.thread_queue import ThreadQueueManager  # noqa: E402
from maestro.vema.events import EventLog  # noqa: E402
from maestro.vema.gateway import RequestGateway  # noqa: E402
from maestro.vema.ledger import RequestLedger  # noqa: E402
from maestro.vema.session_query import opaque_session_ref  # noqa: E402
from maestro.vema.types import VemaHints, VemaRequest  # noqa: E402


def _proj(pid: str = "maestro") -> ProjectEntry:
    return ProjectEntry(
        id=pid,
        host="lu-zero",
        kind="bot",
        path=Path("/tmp/" + pid),
        summary=pid,
        context_rel="CONTEXT.md",
        aliases=(),
        active=True,
        ssh_alias="",
    )


def _catalog() -> CatalogIndex:
    p = _proj()
    return CatalogIndex(
        local_host="lu-zero",
        hosts={
            "lu-zero": HostCatalog(
                host="lu-zero",
                description="local",
                ssh_alias="",
                projects=(p,),
            )
        },
    )


def _rec(thread_id: int, *, owner_id: int = 7, name: str = "vega work") -> SessionRecord:
    return SessionRecord(
        thread_id=thread_id,
        cursor_chat_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        workspace="/tmp",
        project_id="maestro",
        host="lu-zero",
        owner_id=owner_id,
        parent_channel_id=1,
        anchor_message_id=1,
        status="active",
        created_at="2026-12-12T00:00:00+00:00",
        last_activity_at="2026-12-12T12:00:00+00:00",
        thread_name=name,
    )


def _gw(tmp: Path, store: SessionStore) -> RequestGateway:
    return RequestGateway(
        store=store,
        catalog=_catalog(),
        queues=ThreadQueueManager(max_queue=5),
        ledger=RequestLedger(tmp / "ledger.json"),
        events=EventLog(tmp / "events.json"),
        lifecycle=None,
        version="test",
    )


class GatewayQueryTests(unittest.TestCase):
    def test_list_sessions_and_health(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                store.upsert(_rec(100, owner_id=7))
                store.upsert(_rec(101, owner_id=99))
                gw = _gw(tmp, store)
                health = await gw.handle(
                    VemaRequest(kind="query", owner_id=7, op="health")
                )
                self.assertTrue(health.ok)
                self.assertEqual(health.data["status"], "ok")
                listed = await gw.handle(
                    VemaRequest(kind="query", owner_id=7, op="list_sessions")
                )
                self.assertEqual(len(listed.data["sessions"]), 1)
                projects = await gw.handle(
                    VemaRequest(kind="query", owner_id=7, op="list_projects")
                )
                self.assertEqual(len(projects.data["projects"]), 1)

        asyncio.run(_run())

    def test_busy_not_inferred_from_active(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                rec = _rec(200)
                store.upsert(rec)
                gw = _gw(tmp, store)
                ref = opaque_session_ref(rec)
                q = await gw.handle(
                    VemaRequest(
                        kind="query",
                        owner_id=7,
                        op="queue_state",
                        session_ref=ref,
                    )
                )
                self.assertTrue(q.ok)
                self.assertFalse(q.data["busy"])
                self.assertEqual(q.data["status"], "active")
                self.assertEqual(q.data["execution"], "idle")

        asyncio.run(_run())


class GatewayWorkTests(unittest.TestCase):
    def test_info_path_no_lifecycle(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                gw = _gw(tmp, store)
                resp = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="",
                        hints=VemaHints(prefer="info"),
                        client_request_id="info-1",
                    )
                )
                self.assertTrue(resp.ok)
                self.assertEqual(resp.action, "info")
                self.assertEqual(resp.state, "completed")

        asyncio.run(_run())

    def test_idempotent_client_request_id(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                gw = _gw(tmp, store)
                first = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="do something new",
                        hints=VemaHints(prefer="create"),
                        client_request_id="dup-1",
                    )
                )
                second = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="do something new",
                        hints=VemaHints(prefer="create"),
                        client_request_id="dup-1",
                    )
                )
                self.assertEqual(first.request_id, second.request_id)
                self.assertTrue(second.data.get("idempotent"))

        asyncio.run(_run())

    def test_exact_session_ref_resume_ack(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                rec = _rec(300, name="redmine docs")
                store.upsert(rec)
                gw = _gw(tmp, store)
                ref = opaque_session_ref(rec)
                resp = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="continue the docs",
                        hints=VemaHints(session_ref=ref),
                        client_request_id="resume-1",
                    )
                )
                self.assertTrue(resp.ok)
                self.assertEqual(resp.action, "resume")
                self.assertEqual(resp.data.get("lifecycle"), "unwired")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
