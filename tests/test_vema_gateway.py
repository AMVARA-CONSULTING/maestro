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
from maestro.session_summary import SessionSummary  # noqa: E402
from maestro.sessions import SessionRecord, SessionStore  # noqa: E402
from maestro.smart_session import SmartSessionSettings  # noqa: E402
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


def _gw(
    tmp: Path,
    store: SessionStore,
    *,
    mode: str = "active",
    skip_llm: bool = True,
) -> RequestGateway:
    return RequestGateway(
        store=store,
        catalog=_catalog(),
        queues=ThreadQueueManager(max_queue=5),
        ledger=RequestLedger(tmp / "ledger.json"),
        events=EventLog(tmp / "events.json"),
        lifecycle=None,
        version="test",
        smart_settings=SmartSessionSettings(mode=mode),
        skip_llm=skip_llm,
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
                self.assertEqual(resp.data.get("session_ref"), ref)

        asyncio.run(_run())

    def test_mode_off_requires_ref_or_prefer(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                store.upsert(_rec(301))
                gw = _gw(tmp, store, mode="off")
                resp = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="continue docs without a ref",
                        client_request_id="off-1",
                    )
                )
                self.assertEqual(resp.action, "clarify")
                self.assertEqual(resp.state, "need_clarification")

        asyncio.run(_run())

    def test_clarify_round_trip_reuses_request(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                a = _rec(410, name="alpha")
                a.session_summary = SessionSummary(
                    purpose="Helio-3 The Lab ops",
                    current_focus="sentinel",
                    keywords=["helio-3", "the-lab"],
                    updated_at="2026-12-12T00:00:00+00:00",
                )
                b = _rec(411, name="beta")
                b.session_summary = SessionSummary(
                    purpose="Helio-3 Moon outreach",
                    current_focus="octopus",
                    keywords=["helio-3", "moon"],
                    updated_at="2026-12-12T00:00:00+00:00",
                )
                store.upsert(a)
                store.upsert(b)
                gw = _gw(tmp, store, mode="active", skip_llm=True)
                first = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="Continue Helio-3 work",
                        hints=VemaHints(project_id="maestro"),
                        client_request_id="clarify-1",
                    )
                )
                # Heuristic may clarify or resume; force clarify path via ledger.
                if first.action != "clarify":
                    # Seed a pending clarify manually for round-trip coverage.
                    entry = gw.ledger.create(
                        owner_id=7,
                        kind="work",
                        state="need_clarification",
                        prompt="Continue Helio-3 work",
                        action="clarify",
                        meta={
                            "candidate_refs": [
                                opaque_session_ref(a),
                                opaque_session_ref(b),
                            ]
                        },
                    )
                    rid = entry.request_id
                else:
                    rid = first.request_id
                ref = opaque_session_ref(a)
                second = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="",
                        session_ref=ref,
                        filters={"clarify_request_id": rid},
                        client_request_id="clarify-1b",
                    )
                )
                self.assertEqual(second.request_id, rid)
                self.assertIn(second.action, {"resume", "queue"})
                self.assertEqual(second.data.get("session_ref"), ref)

        asyncio.run(_run())

    def test_invalid_session_ref_clarifies(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                store = SessionStore(tmp / "sessions.json")
                gw = _gw(tmp, store)
                resp = await gw.handle(
                    VemaRequest(
                        kind="work",
                        owner_id=7,
                        prompt="x",
                        hints=VemaHints(session_ref="vs_deadbeefdeadbeef"),
                        client_request_id="bad-ref",
                    )
                )
                self.assertEqual(resp.action, "clarify")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
