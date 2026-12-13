"""Smart Session Resolver — native resume/create/clarify for NL ca_persist.

Python ranks candidates; Gemma 4 decides; Cursor ephemeral is fallback.
``smart_session.mode``: off | shadow | active. Shadow never executes.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Literal

from maestro.sessions import SessionRecord, SessionStore
from maestro.vema.session_query import opaque_session_ref, resolve_thread_id_from_ref

logger = logging.getLogger(__name__)

DecisionKind = Literal["resume", "create", "clarify", "skip"]

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_\-]{1,47}", re.IGNORECASE)

EXTERNAL_ROUTE_ANNOTATION = (
    "### External route (Smart Session)\n"
    "This message was routed into this existing persist thread from outside "
    "(NL @Maestro / Smart Session Resolver). Account for work already done in "
    "this Cursor chat before repeating actions. Do not restart the same task "
    "from scratch unless the operator explicitly asks.\n\n"
    "### Operator request\n"
)


@dataclass(frozen=True)
class SmartSessionSettings:
    """Feature flags. Default: metadata on, routing off (shadow optional)."""

    #: Collect / persist session_summary (sidecar + store).
    metadata_enabled: bool = True
    #: Ask Cursor for sidecar when purpose missing (inject instructions).
    request_summary_on_first_turn: bool = True
    #: off | shadow | active
    mode: str = "off"
    #: Max candidates passed to Gemma / shadow log.
    max_candidates: int = 5
    #: Soft expansion when top score is weak.
    expand_candidates: int = 10
    #: Ollama model id for semantic resolve.
    gemma_model: str = "gemma4:latest"
    gemma_timeout_s: float = 20.0
    cursor_fallback_enabled: bool = True
    cursor_fallback_timeout_s: float = 90.0


def parse_smart_session_settings(raw: object) -> SmartSessionSettings:
    if not isinstance(raw, dict):
        return SmartSessionSettings()
    mode = str(raw.get("mode") or "off").strip().casefold()
    if mode not in {"off", "shadow", "active"}:
        mode = "off"
    max_c = int(raw.get("max_candidates") or 5)
    exp = int(raw.get("expand_candidates") or 10)
    gemma_model = str(raw.get("gemma_model") or "gemma4:latest").strip() or "gemma4:latest"
    try:
        gemma_timeout = float(raw.get("gemma_timeout_s") or 20.0)
    except (TypeError, ValueError):
        gemma_timeout = 20.0
    try:
        cursor_timeout = float(raw.get("cursor_fallback_timeout_s") or 90.0)
    except (TypeError, ValueError):
        cursor_timeout = 90.0
    return SmartSessionSettings(
        metadata_enabled=bool(raw.get("metadata_enabled", True)),
        request_summary_on_first_turn=bool(
            raw.get("request_summary_on_first_turn", True)
        ),
        mode=mode,
        max_candidates=max(1, min(20, max_c)),
        expand_candidates=max(1, min(40, exp)),
        gemma_model=gemma_model,
        gemma_timeout_s=max(5.0, min(120.0, gemma_timeout)),
        cursor_fallback_enabled=bool(raw.get("cursor_fallback_enabled", True)),
        cursor_fallback_timeout_s=max(15.0, min(300.0, cursor_timeout)),
    )


@dataclass(frozen=True)
class SessionCandidate:
    thread_id: int
    session_ref: str
    project_id: str
    purpose: str
    current_focus: str
    keywords: tuple[str, ...]
    last_activity_at: str
    thread_name: str
    score: float
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResolveDecision:
    decision: DecisionKind
    session_ref: str | None = None
    thread_id: int | None = None
    candidate_refs: tuple[str, ...] = ()
    reason: str = ""
    shadow: bool = False
    candidates: tuple[SessionCandidate, ...] = ()
    source: str = "python"  # python | gemma | cursor | safe_fallback


@dataclass(frozen=True)
class StageLatency:
    rank_s: float = 0.0
    gemma_s: float = 0.0
    cursor_s: float = 0.0
    total_s: float = 0.0


@dataclass(frozen=True)
class PipelineResult:
    """Full resolve outcome for shadow logging or active execution."""

    correlation_id: str
    decision: ResolveDecision
    latencies: StageLatency
    gemma_raw: str = ""
    cursor_raw: str = ""
    validation_errors: tuple[str, ...] = ()
    production_behavior: str = "create"  # what Discord will still do in shadow
    fallback_used: bool = False


def annotate_external_route(user_text: str) -> str:
    return EXTERNAL_ROUTE_ANNOTATION + (user_text or "").strip()


def _tokens(text: str) -> set[str]:
    return {m.group(0).casefold() for m in _TOKEN_RE.finditer(text or "")}


def _activity_ts(rec: SessionRecord) -> float:
    stamp = rec.activity_timestamp()
    if stamp is None:
        return 0.0
    return stamp.timestamp()


def eligible_sessions_for_operator(
    store: SessionStore,
    *,
    owner_id: int,
    project_id: str | None = None,
) -> list[SessionRecord]:
    """Active sessions owned by the operator (optional project filter)."""
    want_project = (project_id or "").strip().casefold()
    out: list[SessionRecord] = []
    for rec in store.iter_active():
        if int(rec.owner_id) != int(owner_id):
            continue
        if getattr(rec, "smart_session_exclude", False):
            continue
        if want_project and want_project not in {"", "none"}:
            if (rec.project_id or "").casefold() != want_project:
                # Soft: still allow if request project unknown; hard filter only
                # when a concrete project is known.
                pass
        out.append(rec)
    return out


def rank_session_candidates(
    store: SessionStore,
    *,
    owner_id: int,
    request_text: str,
    project_id: str | None = None,
    max_candidates: int = 5,
    expand_if_weak: int = 10,
    now: datetime | None = None,
) -> list[SessionCandidate]:
    """Cheap Python preselection. Does not call an LLM."""
    _ = now  # reserved for future decay curves
    req_tokens = _tokens(request_text)
    req_l = (request_text or "").casefold()
    want_project = (project_id or "").strip().casefold()
    scored: list[SessionCandidate] = []

    for rec in store.iter_active():
        if int(rec.owner_id) != int(owner_id):
            continue
        if getattr(rec, "smart_session_exclude", False):
            continue
        summary = rec.session_summary
        purpose = (summary.purpose if summary else "") or ""
        focus = (summary.current_focus if summary else "") or ""
        kws = tuple(summary.keywords if summary else ())
        # Legacy / empty summary: still candidate (conservative discoverability).
        blob = " ".join(
            [
                purpose,
                focus,
                " ".join(kws),
                rec.project_id or "",
                rec.thread_name or "",
            ]
        ).casefold()
        score = 0.0
        reasons: list[str] = []

        if want_project and want_project not in {"", "none"}:
            if (rec.project_id or "").casefold() == want_project:
                score += 3.0
                reasons.append("project_match")
            else:
                score -= 1.0

        if purpose:
            overlap = req_tokens & _tokens(purpose + " " + focus + " " + " ".join(kws))
            if overlap:
                score += min(6.0, 1.5 * len(overlap))
                reasons.append(f"token_overlap:{len(overlap)}")
            for kw in kws:
                if kw and kw in req_l:
                    score += 2.0
                    reasons.append(f"kw:{kw}")
        else:
            # Weak title/project signal for legacy rows — never authoritative.
            score += 0.25
            reasons.append("legacy_no_summary")
            title_tokens = _tokens(rec.thread_name)
            overlap = req_tokens & title_tokens
            if overlap:
                score += 0.5 * len(overlap)
                reasons.append("weak_title_overlap")

        # Mild recency preference (hours decay).
        age_h = max(0.0, (datetime.now(timezone.utc).timestamp() - _activity_ts(rec)) / 3600.0)
        score += max(0.0, 2.0 - min(2.0, age_h / 24.0))
        if age_h < 6:
            reasons.append("recent")

        scored.append(
            SessionCandidate(
                thread_id=int(rec.thread_id),
                session_ref=opaque_session_ref(rec),
                project_id=str(rec.project_id or "none"),
                purpose=purpose,
                current_focus=focus,
                keywords=kws,
                last_activity_at=str(rec.last_activity_at or rec.created_at or ""),
                thread_name=str(rec.thread_name or ""),
                score=score,
                reasons=tuple(reasons),
            )
        )

    scored.sort(
        key=lambda c: (c.score, c.last_activity_at),
        reverse=True,
    )
    limit = max_candidates
    if scored and scored[0].score < 2.0:
        limit = max(limit, expand_if_weak)
    return scored[:limit]


def heuristic_decision(
    candidates: list[SessionCandidate],
    *,
    request_text: str,
) -> ResolveDecision:
    """Deterministic stand-in until Gemma is wired. Conservative: prefer clarify/create."""
    _ = request_text
    if not candidates:
        return ResolveDecision(
            decision="create",
            reason="no_eligible_sessions",
            candidates=tuple(candidates),
        )
    top = candidates[0]
    # Strong match only when purpose exists and score is clearly ahead.
    if top.purpose and top.score >= 5.0:
        second = candidates[1].score if len(candidates) > 1 else 0.0
        if top.score - second >= 1.5:
            return ResolveDecision(
                decision="resume",
                session_ref=top.session_ref,
                thread_id=top.thread_id,
                reason="python_strong_match",
                candidates=tuple(candidates),
            )
    strong = [c for c in candidates[:3] if c.purpose and c.score >= 3.5]
    if len(strong) >= 2:
        return ResolveDecision(
            decision="clarify",
            candidate_refs=tuple(c.session_ref for c in strong),
            reason="python_ambiguous",
            candidates=tuple(candidates),
        )
    if top.purpose and top.score >= 3.5:
        return ResolveDecision(
            decision="clarify",
            candidate_refs=(top.session_ref,),
            reason="python_uncertain_single",
            candidates=tuple(candidates),
        )
    return ResolveDecision(
        decision="create",
        reason="python_no_confident_match",
        candidates=tuple(candidates),
    )


def resolve_shadow(
    store: SessionStore,
    *,
    owner_id: int,
    request_text: str,
    project_id: str | None,
    settings: SmartSessionSettings,
) -> ResolveDecision:
    """Python-only shadow helper (offline / unit). Prefer ``resolve_pipeline`` live."""
    cands = rank_session_candidates(
        store,
        owner_id=owner_id,
        request_text=request_text,
        project_id=project_id,
        max_candidates=settings.max_candidates,
        expand_if_weak=settings.expand_candidates,
    )
    decision = heuristic_decision(cands, request_text=request_text)
    return ResolveDecision(
        decision=decision.decision,
        session_ref=decision.session_ref,
        thread_id=decision.thread_id,
        candidate_refs=decision.candidate_refs,
        reason=decision.reason,
        shadow=True,
        candidates=tuple(cands),
        source="python",
    )


def validate_decision(
    store: SessionStore,
    decision: ResolveDecision,
    *,
    owner_id: int,
) -> tuple[ResolveDecision, list[str]]:
    """Re-check ownership / active status. Invalid resume → create (safe)."""
    errors: list[str] = []
    if decision.decision != "resume":
        if decision.decision == "clarify":
            kept: list[str] = []
            for ref in decision.candidate_refs:
                tid = resolve_thread_id_from_ref(store, ref)
                if tid is None:
                    errors.append(f"missing_ref:{ref}")
                    continue
                rec = store.get(tid)
                if rec is None or rec.status != "active":
                    errors.append(f"inactive_ref:{ref}")
                    continue
                if int(rec.owner_id) != int(owner_id):
                    errors.append(f"owner_mismatch:{ref}")
                    continue
                kept.append(ref)
            if not kept:
                errors.append("clarify_empty_after_validate")
                return (
                    ResolveDecision(
                        decision="create",
                        reason="clarify_refs_invalid",
                        candidates=decision.candidates,
                        source=decision.source,
                        shadow=decision.shadow,
                    ),
                    errors,
                )
            return (
                ResolveDecision(
                    decision="clarify",
                    candidate_refs=tuple(kept),
                    reason=decision.reason,
                    candidates=decision.candidates,
                    source=decision.source,
                    shadow=decision.shadow,
                ),
                errors,
            )
        return decision, errors

    ref = decision.session_ref
    if not ref:
        errors.append("resume_missing_ref")
        return (
            ResolveDecision(
                decision="create",
                reason="resume_missing_ref",
                candidates=decision.candidates,
                source=decision.source,
                shadow=decision.shadow,
            ),
            errors,
        )
    tid = resolve_thread_id_from_ref(store, ref)
    if tid is None:
        errors.append(f"unknown_ref:{ref}")
        return (
            ResolveDecision(
                decision="create",
                reason="resume_unknown_ref",
                candidates=decision.candidates,
                source=decision.source,
                shadow=decision.shadow,
            ),
            errors,
        )
    rec = store.get(tid)
    if rec is None or rec.status != "active":
        errors.append(f"inactive_thread:{tid}")
        return (
            ResolveDecision(
                decision="create",
                reason="resume_inactive",
                candidates=decision.candidates,
                source=decision.source,
                shadow=decision.shadow,
            ),
            errors,
        )
    if int(rec.owner_id) != int(owner_id):
        errors.append(f"owner_mismatch:{tid}")
        return (
            ResolveDecision(
                decision="create",
                reason="resume_owner_mismatch",
                candidates=decision.candidates,
                source=decision.source,
                shadow=decision.shadow,
            ),
            errors,
        )
    # Never resume legacy rows without purpose (title is not authoritative).
    purpose = ""
    if rec.session_summary is not None:
        purpose = (rec.session_summary.purpose or "").strip()
    if not purpose:
        errors.append(f"resume_no_purpose:{tid}")
        return (
            ResolveDecision(
                decision="create",
                reason="resume_rejected_no_purpose",
                candidates=decision.candidates,
                source=decision.source,
                shadow=decision.shadow,
            ),
            errors,
        )
    return (
        ResolveDecision(
            decision="resume",
            session_ref=ref,
            thread_id=int(tid),
            reason=decision.reason,
            candidates=decision.candidates,
            source=decision.source,
            shadow=decision.shadow,
        ),
        errors,
    )


CursorAgentCaller = Callable[[str], Awaitable[Any]]


async def resolve_pipeline(
    store: SessionStore,
    *,
    owner_id: int,
    request_text: str,
    project_id: str | None,
    settings: SmartSessionSettings,
    ollama_base_url: str,
    ollama_api_key: str,
    cursor_caller: CursorAgentCaller | None = None,
    shadow: bool = False,
    skip_llm: bool = False,
) -> PipelineResult:
    """Rank → Gemma → optional Cursor fallback → validate.

    ``skip_llm`` forces Python heuristic only (offline eval / tests).
    """
    from maestro.smart_session_llm import cursor_resolve_via_agent, gemma_resolve

    correlation_id = uuid.uuid4().hex[:12]
    t0 = time.monotonic()
    # Pick up external backfill written to sessions.json while this process
    # still holds empty in-memory summaries (no full reload required).
    merge = getattr(store, "_merge_summaries_from_disk", None)
    if callable(merge):
        try:
            merge()
        except Exception:
            logger.exception("smart_session disk summary merge failed")
    rank_t0 = time.monotonic()
    cands = rank_session_candidates(
        store,
        owner_id=owner_id,
        request_text=request_text,
        project_id=project_id,
        max_candidates=settings.max_candidates,
        expand_if_weak=settings.expand_candidates,
    )
    rank_s = time.monotonic() - rank_t0
    gemma_s = 0.0
    cursor_s = 0.0
    gemma_raw = ""
    cursor_raw = ""
    fallback_used = False
    validation_errors: list[str] = []

    if not cands:
        decision = ResolveDecision(
            decision="create",
            reason="no_eligible_sessions",
            candidates=(),
            source="python",
            shadow=shadow,
        )
        return PipelineResult(
            correlation_id=correlation_id,
            decision=decision,
            latencies=StageLatency(
                rank_s=rank_s,
                total_s=time.monotonic() - t0,
            ),
            production_behavior="create",
        )

    decision: ResolveDecision | None = None

    if skip_llm:
        decision = heuristic_decision(cands, request_text=request_text)
        decision = ResolveDecision(
            decision=decision.decision,
            session_ref=decision.session_ref,
            thread_id=decision.thread_id,
            candidate_refs=decision.candidate_refs,
            reason=decision.reason,
            candidates=tuple(cands),
            source="python",
            shadow=shadow,
        )
    else:
        gemma_dec, gemma_s, gemma_raw = await gemma_resolve(
            request_text=request_text,
            candidates=cands,
            base_url=ollama_base_url,
            api_key=ollama_api_key,
            model=settings.gemma_model,
            timeout_s=settings.gemma_timeout_s,
        )
        if gemma_dec is not None:
            decision = ResolveDecision(
                decision=gemma_dec.decision,
                session_ref=gemma_dec.session_ref,
                thread_id=gemma_dec.thread_id,
                candidate_refs=gemma_dec.candidate_refs,
                reason=gemma_dec.reason,
                candidates=tuple(cands),
                source="gemma",
                shadow=shadow,
            )
        elif settings.cursor_fallback_enabled and cursor_caller is not None:
            fallback_used = True
            cursor_dec, cursor_s, cursor_raw = await cursor_resolve_via_agent(
                call_agent=cursor_caller,
                request_text=request_text,
                candidates=cands,
            )
            if cursor_dec is not None:
                decision = ResolveDecision(
                    decision=cursor_dec.decision,
                    session_ref=cursor_dec.session_ref,
                    thread_id=cursor_dec.thread_id,
                    candidate_refs=cursor_dec.candidate_refs,
                    reason=cursor_dec.reason,
                    candidates=tuple(cands),
                    source="cursor",
                    shadow=shadow,
                )

        if decision is None:
            # Safe: never invent a resume when both LLMs fail.
            top_refs = tuple(c.session_ref for c in cands[:3] if c.purpose)
            if len(top_refs) >= 2:
                decision = ResolveDecision(
                    decision="clarify",
                    candidate_refs=top_refs,
                    reason="llm_unavailable_ambiguous",
                    candidates=tuple(cands),
                    source="safe_fallback",
                    shadow=shadow,
                )
            else:
                decision = ResolveDecision(
                    decision="create",
                    reason="llm_unavailable_safe_create",
                    candidates=tuple(cands),
                    source="safe_fallback",
                    shadow=shadow,
                )

    decision, validation_errors = validate_decision(
        store, decision, owner_id=owner_id
    )
    decision = ResolveDecision(
        decision=decision.decision,
        session_ref=decision.session_ref,
        thread_id=decision.thread_id,
        candidate_refs=decision.candidate_refs,
        reason=decision.reason,
        candidates=tuple(cands),
        source=decision.source,
        shadow=shadow,
    )

    return PipelineResult(
        correlation_id=correlation_id,
        decision=decision,
        latencies=StageLatency(
            rank_s=rank_s,
            gemma_s=gemma_s,
            cursor_s=cursor_s,
            total_s=time.monotonic() - t0,
        ),
        gemma_raw=gemma_raw[:500],
        cursor_raw=cursor_raw[:500],
        validation_errors=tuple(validation_errors),
        production_behavior="create" if shadow else decision.decision,
        fallback_used=fallback_used,
    )


def format_shadow_ack(pipeline: PipelineResult) -> str:
    """Short Discord status line for Shadow Mode (never executes the decision)."""
    d = pipeline.decision
    lat = pipeline.latencies
    src = d.source or "?"
    gemma = f"{lat.gemma_s:.1f}s" if lat.gemma_s else "n/a"
    cursor = f"{lat.cursor_s:.1f}s" if lat.cursor_s else "n/a"
    ref = d.session_ref or (
        ",".join(d.candidate_refs[:3]) if d.candidate_refs else "-"
    )
    reason = (d.reason or "").strip()
    if len(reason) > 120:
        reason = reason[:117] + "…"
    lines = [
        (
            f"Shadow · would **{d.decision}** · source `{src}` · "
            f"ref `{ref}` · gemma {gemma}"
            + (f" · cursor {cursor}" if lat.cursor_s else "")
        ),
    ]
    if reason:
        lines.append(f"reason: {reason}")
    lines.append("Production still creates a new session.")
    return "\n".join(lines)


def decision_log_payload(
    decision: ResolveDecision,
    *,
    pipeline: PipelineResult | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "decision": decision.decision,
        "session_ref": decision.session_ref,
        "thread_id": decision.thread_id,
        "candidate_refs": list(decision.candidate_refs),
        "reason": decision.reason,
        "shadow": decision.shadow,
        "source": decision.source,
        "candidates": [
            {
                "ref": c.session_ref,
                "thread_id": c.thread_id,
                "project_id": c.project_id,
                "score": round(c.score, 3),
                "purpose": (c.purpose or "")[:120],
                "reasons": list(c.reasons),
            }
            for c in decision.candidates[:10]
        ],
    }
    if pipeline is not None:
        payload["correlation_id"] = pipeline.correlation_id
        payload["latencies"] = {
            "rank_s": round(pipeline.latencies.rank_s, 3),
            "gemma_s": round(pipeline.latencies.gemma_s, 3),
            "cursor_s": round(pipeline.latencies.cursor_s, 3),
            "total_s": round(pipeline.latencies.total_s, 3),
        }
        payload["fallback_used"] = pipeline.fallback_used
        payload["validation_errors"] = list(pipeline.validation_errors)
        payload["production_behavior"] = pipeline.production_behavior
        payload["candidate_count"] = len(decision.candidates)
    return payload


def settings_from_bot(settings: Any) -> SmartSessionSettings:
    """Build SmartSessionSettings from Maestro Settings object."""
    return SmartSessionSettings(
        metadata_enabled=bool(
            getattr(settings, "smart_session_metadata_enabled", True)
        ),
        request_summary_on_first_turn=bool(
            getattr(settings, "smart_session_request_summary", True)
        ),
        mode=str(getattr(settings, "smart_session_mode", "off") or "off"),
        max_candidates=int(
            getattr(settings, "smart_session_max_candidates", 5) or 5
        ),
        expand_candidates=int(
            getattr(settings, "smart_session_expand_candidates", 10) or 10
        ),
        gemma_model=str(
            getattr(settings, "smart_session_gemma_model", "gemma4:latest")
            or "gemma4:latest"
        ),
        gemma_timeout_s=float(
            getattr(settings, "smart_session_gemma_timeout_s", 25.0) or 25.0
        ),
        cursor_fallback_enabled=bool(
            getattr(settings, "smart_session_cursor_fallback_enabled", True)
        ),
        cursor_fallback_timeout_s=float(
            getattr(settings, "smart_session_cursor_fallback_timeout_s", 90.0)
            or 90.0
        ),
    )
