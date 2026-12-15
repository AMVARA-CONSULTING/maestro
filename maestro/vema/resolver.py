"""VEMA work resolution via the shared Smart Session ``resolve_pipeline``.

Keeps a thin compatibility surface (``ResolveResult``, ``candidates_payload``)
for the Request Gateway. Does **not** maintain a second heuristic brain.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from maestro.catalog import CatalogIndex
from maestro.sessions import SessionRecord, SessionStore
from maestro.smart_session import (
    CursorAgentCaller,
    ResolveDecision,
    SessionCandidate,
    SmartSessionSettings,
    resolve_pipeline,
)
from maestro.vema.session_query import opaque_session_ref, session_to_dto
from maestro.vema.types import VemaRequest

logger = logging.getLogger(__name__)

CursorCaller = CursorAgentCaller


@dataclass(frozen=True)
class MatchCandidate:
    """Gateway clarify-option row (backed by a SessionRecord)."""

    rec: SessionRecord
    score: float
    reasons: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        return opaque_session_ref(self.rec)


@dataclass(frozen=True)
class ResolveResult:
    action: str  # info | oneshot | resume | queue | create | clarify | status_unavailable
    state: str
    message: str
    session_ref: str = ""
    thread_id: int | None = None
    project_id: str = ""
    candidates: tuple[MatchCandidate, ...] = ()
    score: float = 0.0
    correlation_id: str = ""
    source: str = ""  # gemma | cursor | python | session_ref | prefer | safe_fallback
    mode: str = ""
    proposed_decision: str = ""  # shadow: what would have executed
    meta: dict[str, Any] | None = None


def _busy(busy_fn: Any | None, thread_id: int) -> bool:
    if not callable(busy_fn):
        return False
    try:
        return bool(busy_fn(int(thread_id)))
    except Exception:
        return False


def _match_from_rec(
    rec: SessionRecord, *, score: float = 1.0, reasons: tuple[str, ...] = ()
) -> MatchCandidate:
    return MatchCandidate(rec=rec, score=score, reasons=reasons)


def _match_from_cand(store: SessionStore, cand: SessionCandidate) -> MatchCandidate | None:
    rec = store.get(int(cand.thread_id))
    if rec is None:
        return None
    return MatchCandidate(
        rec=rec,
        score=float(cand.score),
        reasons=tuple(cand.reasons),
    )


def _resume_or_queue(
    rec: SessionRecord,
    *,
    busy_fn: Any | None,
    message: str,
    source: str,
    correlation_id: str = "",
    score: float = 1.0,
    candidates: tuple[MatchCandidate, ...] = (),
    mode: str = "",
) -> ResolveResult:
    busy = _busy(busy_fn, int(rec.thread_id))
    return ResolveResult(
        action="queue" if busy else "resume",
        state="queued" if busy else "accepted",
        message=message,
        session_ref=opaque_session_ref(rec),
        thread_id=int(rec.thread_id),
        project_id=str(rec.project_id or ""),
        score=score,
        candidates=candidates or (_match_from_rec(rec, score=score, reasons=(source,)),),
        correlation_id=correlation_id,
        source=source,
        mode=mode,
    )


def validate_session_ref(
    store: SessionStore,
    *,
    owner_id: int,
    session_ref: str,
    project_id: str | None = None,
) -> tuple[SessionRecord | None, str]:
    """Return (record, error_message). error empty on success."""
    ref = (session_ref or "").strip()
    if not ref:
        return None, "session_ref required"
    from maestro.vema.session_query import resolve_thread_id_from_ref

    tid = resolve_thread_id_from_ref(store, ref)
    if tid is None:
        return None, "session_ref not found"
    rec = store.get_active(tid)
    if rec is None:
        return None, "session_ref not active"
    if int(rec.owner_id) != int(owner_id):
        return None, "session_ref not authorized"
    if getattr(rec, "smart_session_exclude", False):
        return None, "session_ref excluded from Smart Session"
    want = (project_id or "").strip().casefold()
    if want and want not in {"", "none"}:
        if (rec.project_id or "").casefold() != want:
            return None, "session_ref project mismatch"
    return rec, ""


def _decision_to_matches(
    store: SessionStore, decision: ResolveDecision
) -> tuple[MatchCandidate, ...]:
    out: list[MatchCandidate] = []
    seen: set[int] = set()
    for cand in decision.candidates:
        m = _match_from_cand(store, cand)
        if m is None or int(m.rec.thread_id) in seen:
            continue
        seen.add(int(m.rec.thread_id))
        out.append(m)
    if decision.session_ref and decision.thread_id is not None:
        rec = store.get(int(decision.thread_id))
        if rec is not None and int(rec.thread_id) not in seen:
            out.insert(0, _match_from_rec(rec, score=1.0, reasons=("decision",)))
    for ref in decision.candidate_refs:
        from maestro.vema.session_query import resolve_thread_id_from_ref

        tid = resolve_thread_id_from_ref(store, ref)
        if tid is None or tid in seen:
            continue
        rec = store.get(tid)
        if rec is None:
            continue
        seen.add(tid)
        out.append(_match_from_rec(rec, score=0.5, reasons=("candidate_ref",)))
    return tuple(out[:5])


async def resolve_work(
    req: VemaRequest,
    *,
    store: SessionStore,
    catalog: CatalogIndex,
    busy_fn: Any | None = None,
    smart_settings: SmartSessionSettings | None = None,
    ollama_base_url: str = "",
    ollama_api_key: str = "",
    cursor_caller: CursorCaller | None = None,
    skip_llm: bool = False,
) -> ResolveResult:
    """Decide HOW for a VEMA work request using the native Smart Session pipeline."""
    hints = req.hints
    prefer = (hints.prefer or "").strip().casefold()
    prompt = (req.prompt or "").strip()
    mode = (smart_settings.mode if smart_settings else "off").strip().casefold()
    if mode not in {"off", "shadow", "active"}:
        mode = "off"
    project_id = (hints.project_id or "").strip()

    if prefer == "info" or not prompt:
        return ResolveResult(
            action="info",
            state="accepted",
            message="Information query path (no Cursor).",
            project_id=project_id,
            source="prefer",
            mode=mode,
        )

    if project_id and catalog.get(project_id) is None:
        return ResolveResult(
            action="clarify",
            state="need_clarification",
            message=f"Unknown project_id '{project_id}'.",
            project_id=project_id,
            source="prefer",
            mode=mode,
        )

    # VEGA 0.0.130 contract: prefer=resume / hints.resume_only never creates.
    # Invalid/missing session_ref → reject; never smart-resolve or create.
    resume_only = prefer == "resume" or bool(getattr(hints, "resume_only", False))

    if resume_only:
        ref_ro = (req.session_ref or hints.session_ref or "").strip()
        if not ref_ro:
            return ResolveResult(
                action="clarify",
                state="need_clarification",
                message=(
                    "resume_only requires a valid session_ref; "
                    "refusing to create or smart-resolve."
                ),
                project_id=project_id,
                source="prefer",
                mode=mode,
                proposed_decision="resume",
            )
        hit, err = validate_session_ref(
            store, owner_id=req.owner_id, session_ref=ref_ro, project_id=project_id or None
        )
        if hit is None:
            return ResolveResult(
                action="clarify",
                state="need_clarification",
                message=err
                or "resume_only session_ref not usable; refusing to create.",
                project_id=project_id,
                source="session_ref",
                mode=mode,
                proposed_decision="resume",
            )
        return _resume_or_queue(
            hit,
            busy_fn=busy_fn,
            message="resume_only: exact session_ref match.",
            source="prefer",
            mode=mode,
        )

    # Explicit session_ref fast path (authorized + active + not excluded).
    ref = (req.session_ref or hints.session_ref or "").strip()
    if ref:
        hit, err = validate_session_ref(
            store, owner_id=req.owner_id, session_ref=ref, project_id=project_id or None
        )
        if hit is None:
            return ResolveResult(
                action="clarify",
                state="need_clarification",
                message=err or "session_ref not usable",
                project_id=project_id,
                source="session_ref",
                mode=mode,
            )
        return _resume_or_queue(
            hit,
            busy_fn=busy_fn,
            message="Exact session_ref match.",
            source="session_ref",
            mode=mode,
        )

    if prefer == "oneshot":
        return ResolveResult(
            action="oneshot",
            state="accepted",
            message="Bounded one-shot preferred by hint.",
            project_id=project_id,
            source="prefer",
            mode=mode,
        )

    if prefer in {"create", "persist"}:
        return ResolveResult(
            action="create",
            state="accepted",
            message="New persist session preferred by hint.",
            project_id=project_id,
            source="prefer",
            mode=mode,
        )

    # mode=off: no semantic LLM routing without an explicit ref / prefer.
    if mode == "off":
        return ResolveResult(
            action="clarify",
            state="need_clarification",
            message=(
                "Smart Session mode is off; provide hints.session_ref "
                "or hints.prefer (create|oneshot|info)."
            ),
            project_id=project_id,
            source="prefer",
            mode=mode,
        )

    ss = smart_settings or SmartSessionSettings(mode=mode)
    pipeline = await resolve_pipeline(
        store,
        owner_id=req.owner_id,
        request_text=prompt,
        project_id=project_id or None,
        settings=ss,
        ollama_base_url=ollama_base_url or "http://127.0.0.1:11434",
        ollama_api_key=ollama_api_key or "",
        cursor_caller=cursor_caller,
        shadow=(mode == "shadow"),
        skip_llm=skip_llm,
    )
    decision = pipeline.decision
    matches = _decision_to_matches(store, decision)
    corr = pipeline.correlation_id
    src = decision.source or "python"

    # Resolution failure must not silently create.
    if src == "safe_fallback" and decision.decision == "create":
        return ResolveResult(
            action="status_unavailable",
            state="status_unavailable",
            message=(
                "Smart Session resolver unavailable; "
                "not creating a session. Retry or pass session_ref."
            ),
            project_id=project_id,
            candidates=matches,
            correlation_id=corr,
            source=src,
            mode=mode,
            proposed_decision="create",
            meta={"fallback_used": pipeline.fallback_used},
        )

    if decision.decision == "clarify":
        return ResolveResult(
            action="clarify",
            state="need_clarification",
            message=decision.reason or "Multiple or uncertain session matches.",
            project_id=project_id,
            session_ref=decision.session_ref or "",
            thread_id=decision.thread_id,
            candidates=matches,
            correlation_id=corr,
            source=src,
            mode=mode,
            proposed_decision="clarify",
            meta={
                "candidate_refs": list(decision.candidate_refs)
                or [m.ref for m in matches],
                "latencies": {
                    "gemma_s": round(pipeline.latencies.gemma_s, 3),
                    "cursor_s": round(pipeline.latencies.cursor_s, 3),
                    "total_s": round(pipeline.latencies.total_s, 3),
                },
            },
        )

    if decision.decision == "resume" and decision.thread_id is not None:
        rec = store.get_active(int(decision.thread_id))
        if rec is None or int(rec.owner_id) != int(req.owner_id):
            return ResolveResult(
                action="status_unavailable",
                state="status_unavailable",
                message="Resolved session missing or unauthorized.",
                correlation_id=corr,
                source=src,
                mode=mode,
                proposed_decision="resume",
            )
        if getattr(rec, "smart_session_exclude", False):
            return ResolveResult(
                action="clarify",
                state="need_clarification",
                message="Resolved session is excluded from Smart Session.",
                correlation_id=corr,
                source=src,
                mode=mode,
                proposed_decision="resume",
            )
        result = _resume_or_queue(
            rec,
            busy_fn=busy_fn,
            message=decision.reason or "Smart Session resume.",
            source=src,
            correlation_id=corr,
            score=matches[0].score if matches else 1.0,
            candidates=matches,
            mode=mode,
        )
        # Shadow: Discord parity — do not execute resume; force create path.
        if mode == "shadow":
            return ResolveResult(
                action="create",
                state="accepted",
                message=(
                    f"Shadow mode: would resume {result.session_ref}; "
                    "creating new persist session instead."
                ),
                project_id=project_id or result.project_id,
                candidates=matches,
                correlation_id=corr,
                source=src,
                mode=mode,
                proposed_decision="resume",
                meta={
                    "would_session_ref": result.session_ref,
                    "would_thread_id": result.thread_id,
                },
            )
        return result

    # create
    if mode == "shadow":
        return ResolveResult(
            action="create",
            state="accepted",
            message=decision.reason or "Shadow/create: new persist session.",
            project_id=project_id,
            candidates=matches,
            correlation_id=corr,
            source=src,
            mode=mode,
            proposed_decision="create",
        )
    return ResolveResult(
        action="create",
        state="accepted",
        message=decision.reason or "Smart Session create.",
        project_id=project_id,
        candidates=matches,
        correlation_id=corr,
        source=src,
        mode=mode,
        proposed_decision="create",
    )


def candidates_payload(
    cands: tuple[MatchCandidate, ...] | list[MatchCandidate],
) -> list[dict]:
    out: list[dict] = []
    for c in cands:
        dto = session_to_dto(c.rec)
        out.append(
            {
                "ref": c.ref,
                "score": round(c.score, 3),
                "reasons": list(c.reasons),
                "session": dto.to_dict(),
            }
        )
    return out
