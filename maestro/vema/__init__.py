"""VEMA Phase 1 — Maestro Request Gateway (in-process).

Qwen/VEGA decide WHEN to call Maestro. This package decides HOW using
SessionStore, CatalogIndex, and ThreadQueueManager — not a second NL brain.

Import ``RequestGateway`` from ``maestro.vema.gateway`` (not here) to avoid
circular imports with ``smart_session``.
"""

from __future__ import annotations

from maestro.vema.session_query import (
    ProjectDTO,
    SessionDTO,
    list_projects_dto,
    list_sessions_for_operator,
    session_to_dto,
)
from maestro.vema.types import VemaRequest, VemaResponse

__all__ = [
    "ProjectDTO",
    "SessionDTO",
    "VemaRequest",
    "VemaResponse",
    "list_projects_dto",
    "list_sessions_for_operator",
    "session_to_dto",
]
