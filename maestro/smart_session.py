"""Smart Session Resolver — native resume/create/clarify for NL ca_persist.

Stage A/C scaffolding: metadata-aware Python preselection + decision schema +
shadow logging. Live routing stays off until ``smart_session.mode`` allows it.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from maestro.sessions import SessionRecord, SessionStore
from maestro.vema.session_query import opaque_session_ref

logger = logging.getLogger(__name__)

DecisionKind = Literal["resume", "create", "clarify", "skip"]

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_\-]{1,47}", re.IGNORECASE)


@dataclass(frozen=True)
class SmartSessionSettings:
    """Feature flags. Default: metadata on, routing off (shadow optional)."""

    #: Collect / persist session_summary (sidecar + store).
    metadata_enabled: bool = True
    #: Ask Cursor for sidecar when purpose missing (inject instructions).
    request_summary_on_first_turn: bool = True
    #: off | shadow | active
    mode: str = "off"
    #: Max candidates passed to a future Gemma step / shadow log.
    max_candidates: int = 5
    #: Soft expansion when top score is weak.
    expand_candidates: int = 10


def parse_smart_session_settings(raw: object) -> SmartSessionSettings:
    if not isinstance(raw, dict):
        return SmartSessionSettings()
    mode = str(raw.get("mode") or "off").strip().casefold()
    if mode not in {"off", "shadow", "active"}:
        mode = "off"
    max_c = int(raw.get("max_candidates") or 5)
    exp = int(raw.get("expand_candidates") or 10)
    return SmartSessionSettings(
        metadata_enabled=bool(raw.get("metadata_enabled", True)),
        request_summary_on_first_turn=bool(
            raw.get("request_summary_on_first_turn", True)
        ),
        mode=mode,
        max_candidates=max(1, min(20, max_c)),
        expand_candidates=max(1, min(40, exp)),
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
    """Compute a decision for logging only (shadow) or future active routing."""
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
    )


def decision_log_payload(decision: ResolveDecision) -> dict[str, Any]:
    return {
        "decision": decision.decision,
        "session_ref": decision.session_ref,
        "thread_id": decision.thread_id,
        "candidate_refs": list(decision.candidate_refs),
        "reason": decision.reason,
        "shadow": decision.shadow,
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
