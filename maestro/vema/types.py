"""Structured VEMA request/response DTOs (JSON-serializable)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


QUERY_OPS = frozenset(
    {
        "health",
        "list_projects",
        "list_sessions",
        "session_meta",
        "queue_state",
        "request_status",
    }
)

WORK_ACTIONS = frozenset(
    {
        "info",
        "oneshot",
        "resume",
        "queue",
        "create",
        "clarify",
        "status_unavailable",
    }
)

REQUEST_STATES = frozenset(
    {
        "received",
        "accepted",
        "queued",
        "running",
        "completed",
        "failed",
        "need_clarification",
        "status_unavailable",
    }
)


@dataclass
class VemaHints:
    project_id: str | None = None
    host: str | None = None
    session_ref: str | None = None
    topic: str | None = None
    prefer: str | None = None  # oneshot | persist | resume | info | create
    resume_only: bool = False  # when true (or prefer=resume): never create / smart-fallback

    @classmethod
    def from_mapping(cls, raw: Any) -> VemaHints:
        if not isinstance(raw, dict):
            return cls()
        prefer = _opt_str(raw.get("prefer"))
        resume_only = bool(raw.get("resume_only")) or (
            (prefer or "").casefold() == "resume"
        )
        return cls(
            project_id=_opt_str(raw.get("project_id")),
            host=_opt_str(raw.get("host")),
            session_ref=_opt_str(raw.get("session_ref")),
            topic=_opt_str(raw.get("topic")),
            prefer=prefer,
            resume_only=resume_only,
        )


@dataclass
class VemaRequest:
    """Ingress from VEGA (or tests). Structured — not free-form NL routing."""

    kind: str  # query | work
    owner_id: int
    client_request_id: str = ""
    op: str = ""  # query ops
    prompt: str = ""
    hints: VemaHints = field(default_factory=VemaHints)
    session_ref: str | None = None
    filters: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, raw: Any, *, owner_id: int) -> VemaRequest:
        if not isinstance(raw, dict):
            raise ValueError("request body must be a JSON object")
        kind = str(raw.get("kind") or "").strip().casefold()
        if kind not in {"query", "work"}:
            raise ValueError("kind must be 'query' or 'work'")
        hints = VemaHints.from_mapping(raw.get("hints"))
        filters = raw.get("filters") if isinstance(raw.get("filters"), dict) else {}
        session_ref = _opt_str(raw.get("session_ref")) or hints.session_ref
        # Keep top-level and hints.session_ref aligned (VEGA may send either).
        if session_ref and hints.session_ref != session_ref:
            hints = VemaHints(
                project_id=hints.project_id,
                host=hints.host,
                session_ref=session_ref,
                topic=hints.topic,
                prefer=hints.prefer,
                resume_only=hints.resume_only,
            )
        return cls(
            kind=kind,
            owner_id=int(owner_id),
            client_request_id=str(raw.get("client_request_id") or "").strip(),
            op=str(raw.get("op") or "").strip().casefold(),
            prompt=str(raw.get("prompt") or "").strip(),
            hints=hints,
            session_ref=session_ref,
            filters=dict(filters),
        )


@dataclass
class VemaResponse:
    ok: bool
    kind: str
    state: str = "accepted"
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    request_id: str = ""
    action: str = ""
    clarify_options: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return payload


def _opt_str(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None
