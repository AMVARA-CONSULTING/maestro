"""Transport-independent VEMA Request Gateway (HOW, not WHEN)."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from maestro.catalog import CatalogIndex
from maestro.sessions import SessionStore
from maestro.vema.events import EventLog
from maestro.vema.ledger import RequestLedger
from maestro.vema.lifecycle import LifecycleHooks, LifecycleResult
from maestro.vema.resolver import candidates_payload, resolve_work
from maestro.vema.session_query import (
    list_projects_dto,
    list_sessions_for_operator,
    opaque_session_ref,
    resolve_thread_id_from_ref,
    session_to_dto,
)
from maestro.vema.types import QUERY_OPS, VemaRequest, VemaResponse

logger = logging.getLogger(__name__)


class QueueView(Protocol):
    def is_busy(self, thread_id: int) -> bool: ...

    def queue_len(self, thread_id: int) -> int: ...


class RequestGateway:
    def __init__(
        self,
        *,
        store: SessionStore,
        catalog: CatalogIndex,
        queues: QueueView,
        ledger: RequestLedger,
        events: EventLog,
        lifecycle: LifecycleHooks | None = None,
        version: str = "0.0.0",
    ) -> None:
        self.store = store
        self.catalog = catalog
        self.queues = queues
        self.ledger = ledger
        self.events = events
        self.lifecycle = lifecycle
        self.version = version

    def _busy(self, thread_id: int) -> bool:
        try:
            return bool(self.queues.is_busy(thread_id))
        except Exception:
            return False

    def _qlen(self, thread_id: int) -> int:
        try:
            return int(self.queues.queue_len(thread_id))
        except Exception:
            return 0

    async def handle(self, req: VemaRequest) -> VemaResponse:
        if req.kind == "query":
            return await self.handle_query(req)
        if req.kind == "work":
            return await self.handle_work(req)
        return VemaResponse(
            ok=False,
            kind=req.kind,
            state="failed",
            message="Unsupported kind",
        )

    async def handle_query(self, req: VemaRequest) -> VemaResponse:
        op = (req.op or "").strip().casefold()
        if op not in QUERY_OPS:
            return VemaResponse(
                ok=False,
                kind="query",
                state="failed",
                message=f"Unknown query op '{req.op}'",
            )

        if op == "health":
            return VemaResponse(
                ok=True,
                kind="query",
                state="accepted",
                message="ok",
                data={
                    "status": "ok",
                    "version": self.version,
                    "active_sessions": len(self.store.iter_active()),
                    "busy_threads": getattr(self.queues, "busy_count", lambda: 0)(),
                },
            )

        if op == "list_projects":
            rows = [p.to_dict() for p in list_projects_dto(self.catalog)]
            return VemaResponse(
                ok=True,
                kind="query",
                state="accepted",
                data={"projects": rows},
            )

        if op == "list_sessions":
            project_id = str(req.filters.get("project_id") or "") or None
            host = str(req.filters.get("host") or "") or None
            status = str(req.filters.get("status") or "active")
            rows = list_sessions_for_operator(
                self.store,
                owner_id=req.owner_id,
                project_id=project_id,
                host=host,
                status=status,
                busy_fn=self._busy,
                queue_len_fn=self._qlen,
            )
            return VemaResponse(
                ok=True,
                kind="query",
                state="accepted",
                data={"sessions": [r.to_dict() for r in rows]},
            )

        if op == "session_meta":
            ref = (req.session_ref or "").strip()
            if not ref:
                return VemaResponse(
                    ok=False,
                    kind="query",
                    state="failed",
                    message="session_ref required",
                )
            tid = resolve_thread_id_from_ref(self.store, ref)
            if tid is None:
                return VemaResponse(
                    ok=False,
                    kind="query",
                    state="failed",
                    message="session not found",
                )
            rec = self.store.get(tid)
            if rec is None or int(rec.owner_id) != int(req.owner_id):
                return VemaResponse(
                    ok=False,
                    kind="query",
                    state="failed",
                    message="session not found",
                )
            dto = session_to_dto(
                rec, busy=self._busy(tid), queue_len=self._qlen(tid)
            )
            return VemaResponse(
                ok=True,
                kind="query",
                state="accepted",
                data={"session": dto.to_dict()},
            )

        if op == "queue_state":
            ref = (req.session_ref or "").strip()
            if not ref:
                return VemaResponse(
                    ok=False,
                    kind="query",
                    state="failed",
                    message="session_ref required",
                )
            tid = resolve_thread_id_from_ref(self.store, ref)
            if tid is None:
                return VemaResponse(
                    ok=False,
                    kind="query",
                    state="failed",
                    message="session not found",
                )
            rec = self.store.get(tid)
            if rec is None or int(rec.owner_id) != int(req.owner_id):
                return VemaResponse(
                    ok=False,
                    kind="query",
                    state="failed",
                    message="session not found",
                )
            busy = self._busy(tid)
            qlen = self._qlen(tid)
            return VemaResponse(
                ok=True,
                kind="query",
                state="accepted",
                data={
                    "session_ref": ref,
                    "busy": busy,
                    "queue_len": qlen,
                    # Explicit: active != running
                    "status": rec.status,
                    "execution": "busy" if busy else ("queued" if qlen else "idle"),
                },
            )

        if op == "request_status":
            rid = str(req.filters.get("request_id") or req.client_request_id or "").strip()
            entry = None
            if rid:
                entry = self.ledger.get(rid) or self.ledger.find_by_client(
                    owner_id=req.owner_id, client_request_id=rid
                )
            if entry is None or int(entry.owner_id) != int(req.owner_id):
                return VemaResponse(
                    ok=False,
                    kind="query",
                    state="status_unavailable",
                    message="request not found",
                )
            return VemaResponse(
                ok=True,
                kind="query",
                state=entry.state,
                request_id=entry.request_id,
                action=entry.action,
                message=entry.message,
                data={"request": entry.to_dict()},
            )

        return VemaResponse(
            ok=False, kind="query", state="failed", message="unreachable"
        )

    async def handle_work(self, req: VemaRequest) -> VemaResponse:
        # Idempotent ack for duplicate client_request_id
        if req.client_request_id:
            existing = self.ledger.find_by_client(
                owner_id=req.owner_id, client_request_id=req.client_request_id
            )
            if existing is not None:
                return VemaResponse(
                    ok=True,
                    kind="work",
                    state=existing.state,
                    request_id=existing.request_id,
                    action=existing.action,
                    message=existing.message or "idempotent replay",
                    data={"request": existing.to_dict(), "idempotent": True},
                )

        decision = resolve_work(
            req,
            store=self.store,
            catalog=self.catalog,
            busy_fn=self._busy,
        )

        entry = self.ledger.create(
            owner_id=req.owner_id,
            kind="work",
            state="received",
            client_request_id=req.client_request_id,
            prompt=req.prompt,
            action=decision.action,
            project_id=decision.project_id or (req.hints.project_id or ""),
            session_ref=decision.session_ref,
            thread_id=decision.thread_id,
            message=decision.message,
            meta={"score": decision.score},
        )

        if decision.action == "info":
            # Answer via query-shaped data without Cursor.
            projects = [p.to_dict() for p in list_projects_dto(self.catalog)]
            sessions = [
                s.to_dict()
                for s in list_sessions_for_operator(
                    self.store,
                    owner_id=req.owner_id,
                    project_id=req.hints.project_id,
                    host=req.hints.host,
                    busy_fn=self._busy,
                    queue_len_fn=self._qlen,
                )
            ]
            self.ledger.update(
                entry.request_id,
                state="completed",
                action="info",
                message="Answered from Maestro data",
            )
            self.events.append(
                category="completed",
                owner_id=req.owner_id,
                request_id=entry.request_id,
                message="info completed",
            )
            return VemaResponse(
                ok=True,
                kind="work",
                state="completed",
                request_id=entry.request_id,
                action="info",
                message="Answered from Maestro data (no Cursor).",
                data={"projects": projects, "sessions": sessions},
            )

        if decision.action == "clarify":
            options = candidates_payload(decision.candidates)
            self.ledger.update(
                entry.request_id,
                state="need_clarification",
                action="clarify",
                message=decision.message,
            )
            self.events.append(
                category="clarify",
                owner_id=req.owner_id,
                request_id=entry.request_id,
                message=decision.message,
                data={"options": options},
            )
            return VemaResponse(
                ok=True,
                kind="work",
                state="need_clarification",
                request_id=entry.request_id,
                action="clarify",
                message=decision.message,
                clarify_options=options,
                data={"score": decision.score},
            )

        if decision.action == "status_unavailable":
            self.ledger.update(
                entry.request_id,
                state="status_unavailable",
                action="status_unavailable",
                message=decision.message,
            )
            return VemaResponse(
                ok=False,
                kind="work",
                state="status_unavailable",
                request_id=entry.request_id,
                action="status_unavailable",
                message=decision.message,
            )

        # Execution paths need lifecycle hooks (Discord-backed).
        if self.lifecycle is None:
            self.ledger.update(
                entry.request_id,
                state="accepted",
                action=decision.action,
                message="Resolved; lifecycle not wired (ack only)",
            )
            self.events.append(
                category="status",
                owner_id=req.owner_id,
                request_id=entry.request_id,
                message=f"resolved:{decision.action}",
            )
            return VemaResponse(
                ok=True,
                kind="work",
                state="accepted",
                request_id=entry.request_id,
                action=decision.action,
                message=(
                    f"{decision.message} Lifecycle not wired in this process; "
                    "ack only (no Cursor started)."
                ),
                data={
                    "session_ref": decision.session_ref,
                    "thread_id": decision.thread_id,
                    "project_id": decision.project_id,
                    "candidates": candidates_payload(decision.candidates),
                    "lifecycle": "unwired",
                },
            )

        result = await self._execute_lifecycle(req, decision)
        self.ledger.update(
            entry.request_id,
            state=result.state,
            action=decision.action,
            message=result.message,
            session_ref=result.session_ref or decision.session_ref,
            thread_id=result.thread_id if result.thread_id is not None else decision.thread_id,
        )
        cat = (
            "completed"
            if result.state == "completed"
            else (
                "failed"
                if result.state == "failed"
                else "status"
            )
        )
        self.events.append(
            category=cat,
            owner_id=req.owner_id,
            request_id=entry.request_id,
            message=result.message,
            data=result.meta or {},
        )
        return VemaResponse(
            ok=result.ok,
            kind="work",
            state=result.state,
            request_id=entry.request_id,
            action=decision.action,
            message=result.message,
            data={
                "session_ref": result.session_ref or decision.session_ref,
                "thread_id": result.thread_id,
                "meta": result.meta or {},
            },
        )

    async def _execute_lifecycle(self, req: VemaRequest, decision: Any) -> LifecycleResult:
        assert self.lifecycle is not None
        action = decision.action
        try:
            if action in {"resume", "queue"}:
                if decision.thread_id is None:
                    return LifecycleResult(
                        ok=False,
                        state="failed",
                        message="Missing thread_id for resume/queue",
                    )
                return await self.lifecycle.resume_or_queue(
                    owner_id=req.owner_id,
                    thread_id=int(decision.thread_id),
                    prompt=req.prompt,
                )
            if action == "create":
                return await self.lifecycle.create_persist(
                    owner_id=req.owner_id,
                    prompt=req.prompt,
                    project_id=decision.project_id or (req.hints.project_id or ""),
                )
            if action == "oneshot":
                return await self.lifecycle.run_oneshot(
                    owner_id=req.owner_id,
                    prompt=req.prompt,
                    project_id=decision.project_id or (req.hints.project_id or ""),
                )
        except Exception as e:
            logger.exception("vema lifecycle failed action=%s", action)
            return LifecycleResult(
                ok=False,
                state="failed",
                message=f"{type(e).__name__}: {e}",
            )
        return LifecycleResult(
            ok=False,
            state="failed",
            message=f"Unsupported lifecycle action '{action}'",
        )

    async def list_events(
        self, *, owner_id: int, after: int = 0, limit: int = 100
    ) -> list[dict[str, Any]]:
        return [
            e.to_dict()
            for e in self.events.since(after, owner_id=owner_id, limit=limit)
        ]
