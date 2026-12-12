"""Sanitized session/project queries for VEMA (no Cursor, no secrets)."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from typing import Any

from maestro.catalog import CatalogIndex
from maestro.sessions import SessionRecord, SessionStore


@dataclass(frozen=True)
class SessionDTO:
    """Operator-visible session metadata (no raw Cursor chat UUID)."""

    ref: str
    status: str
    project_id: str
    host: str
    thread_name: str
    created_at: str
    last_activity_at: str
    busy: bool
    queue_len: int
    agent: str
    cursor_model: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ProjectDTO:
    id: str
    name: str
    host: str
    active: bool
    path: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def opaque_session_ref(rec: SessionRecord) -> str:
    """Stable opaque ref derived from thread_id (not a public Discord/Cursor id)."""
    raw = f"vema-sess:{int(rec.thread_id)}".encode()
    digest = hashlib.sha256(raw).hexdigest()[:16]
    return f"vs_{digest}"


def resolve_thread_id_from_ref(store: SessionStore, ref: str) -> int | None:
    """Map opaque ref back to thread_id for authorized callers (internal)."""
    want = (ref or "").strip()
    if not want:
        return None
    for rec in store.iter_all():
        if opaque_session_ref(rec) == want:
            return int(rec.thread_id)
    return None


def session_to_dto(
    rec: SessionRecord,
    *,
    busy: bool = False,
    queue_len: int = 0,
) -> SessionDTO:
    return SessionDTO(
        ref=opaque_session_ref(rec),
        status=str(rec.status or ""),
        project_id=str(rec.project_id or "none"),
        host=str(rec.host or ""),
        thread_name=str(rec.thread_name or ""),
        created_at=str(rec.created_at or ""),
        last_activity_at=str(rec.last_activity_at or rec.created_at or ""),
        busy=bool(busy),
        queue_len=max(0, int(queue_len)),
        agent=str(rec.agent or "cursor"),
        cursor_model=str(rec.cursor_model or "auto"),
    )


def list_sessions_for_operator(
    store: SessionStore,
    *,
    owner_id: int,
    project_id: str | None = None,
    host: str | None = None,
    status: str = "active",
    busy_fn: Any | None = None,
    queue_len_fn: Any | None = None,
) -> list[SessionDTO]:
    """Return sessions owned by ``owner_id`` only (hard ACL)."""
    owner = int(owner_id)
    want_project = (project_id or "").strip().casefold() or None
    want_host = (host or "").strip().casefold() or None
    want_status = (status or "active").strip().casefold()

    candidates = store.iter_by_status(want_status)

    out: list[SessionDTO] = []
    for rec in candidates:
        if int(rec.owner_id) != owner:
            continue
        if want_project and str(rec.project_id or "").casefold() != want_project:
            continue
        if want_host and str(rec.host or "").casefold() != want_host:
            continue
        tid = int(rec.thread_id)
        busy = bool(busy_fn(tid)) if callable(busy_fn) else False
        qlen = int(queue_len_fn(tid)) if callable(queue_len_fn) else 0
        out.append(session_to_dto(rec, busy=busy, queue_len=qlen))

    out.sort(key=lambda d: d.last_activity_at or d.created_at, reverse=True)
    return out


def list_projects_dto(catalog: CatalogIndex) -> list[ProjectDTO]:
    rows: list[ProjectDTO] = []
    for proj in catalog.all_active():
        rows.append(
            ProjectDTO(
                id=str(proj.id),
                name=str(getattr(proj, "summary", None) or proj.id),
                host=str(proj.host),
                active=bool(proj.active),
                path=str(proj.path),
            )
        )
    rows.sort(key=lambda p: (p.host, p.id))
    return rows
