"""Conservative session matching for VEMA work requests."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from maestro.catalog import CatalogIndex
from maestro.sessions import SessionRecord, SessionStore
from maestro.vema.session_query import opaque_session_ref, session_to_dto
from maestro.vema.types import VemaHints, VemaRequest

_TOKEN_RE = re.compile(r"[a-z0-9_]{3,}", re.IGNORECASE)

# Scores below this → clarify even if exactly one candidate remains.
STRONG_MATCH = 0.72
WEAK_MATCH = 0.45


@dataclass(frozen=True)
class MatchCandidate:
    rec: SessionRecord
    score: float
    reasons: tuple[str, ...]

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


def _tokens(text: str) -> set[str]:
    return {t.casefold() for t in _TOKEN_RE.findall(text or "")}


def score_session(
    rec: SessionRecord,
    *,
    prompt: str,
    hints: VemaHints,
) -> MatchCandidate:
    reasons: list[str] = []
    score = 0.0

    if hints.session_ref and opaque_session_ref(rec) == hints.session_ref.strip():
        return MatchCandidate(rec=rec, score=1.0, reasons=("exact_session_ref",))

    if hints.project_id:
        if str(rec.project_id or "").casefold() == hints.project_id.casefold():
            score += 0.45
            reasons.append("project_hint")
        else:
            score -= 0.35
            reasons.append("project_mismatch")

    if hints.host:
        if str(rec.host or "").casefold() == hints.host.casefold():
            score += 0.15
            reasons.append("host_hint")

    blob = f"{rec.thread_name} {rec.project_id} {hints.topic or ''} {prompt}"
    prompt_tokens = _tokens(prompt) | _tokens(hints.topic or "")
    name_tokens = _tokens(rec.thread_name) | _tokens(rec.project_id)
    if prompt_tokens and name_tokens:
        overlap = prompt_tokens & name_tokens
        if overlap:
            ratio = len(overlap) / max(1, len(prompt_tokens))
            score += min(0.40, 0.15 + ratio * 0.40)
            reasons.append(f"token_overlap:{','.join(sorted(overlap)[:4])}")

    # Mild recency bias without claiming busy/running.
    idle = rec.idle_for()
    if idle is not None:
        if idle < 3600:
            score += 0.08
            reasons.append("recent_1h")
        elif idle < 86400:
            score += 0.04
            reasons.append("recent_1d")

    score = max(0.0, min(1.0, score))
    return MatchCandidate(rec=rec, score=score, reasons=tuple(reasons))


def resolve_work(
    req: VemaRequest,
    *,
    store: SessionStore,
    catalog: CatalogIndex,
    busy_fn: Any | None = None,
) -> ResolveResult:
    """Decide HOW without a second NL brain. Prefer clarify over weak resume."""
    hints = req.hints
    prefer = (hints.prefer or "").strip().casefold()
    prompt = req.prompt.strip()

    # Explicit info prefer → never Cursor.
    if prefer == "info" or not prompt:
        return ResolveResult(
            action="info",
            state="accepted",
            message="Information query path (no Cursor).",
            project_id=hints.project_id or "",
        )

    # Catalog project existence check for create/oneshot hints.
    project_id = (hints.project_id or "").strip()
    if project_id and catalog.get(project_id) is None:
        return ResolveResult(
            action="clarify",
            state="need_clarification",
            message=f"Unknown project_id '{project_id}'.",
            project_id=project_id,
        )

    active = [
        r
        for r in store.iter_active()
        if int(r.owner_id) == int(req.owner_id)
    ]

    # Hard filter by project/host when provided.
    filtered = active
    if project_id:
        filtered = [
            r for r in filtered if str(r.project_id or "").casefold() == project_id.casefold()
        ]
    if hints.host:
        filtered = [
            r
            for r in filtered
            if str(r.host or "").casefold() == hints.host.casefold()
        ]

    if hints.session_ref:
        hit = next(
            (r for r in active if opaque_session_ref(r) == hints.session_ref.strip()),
            None,
        )
        if hit is None:
            return ResolveResult(
                action="clarify",
                state="need_clarification",
                message="session_ref not found for this operator.",
            )
        if int(hit.owner_id) != int(req.owner_id):
            return ResolveResult(
                action="clarify",
                state="need_clarification",
                message="session_ref not authorized.",
            )
        busy = bool(busy_fn(int(hit.thread_id))) if callable(busy_fn) else False
        action = "queue" if busy else "resume"
        return ResolveResult(
            action=action,
            state="accepted" if not busy else "queued",
            message="Exact session_ref match.",
            session_ref=opaque_session_ref(hit),
            thread_id=int(hit.thread_id),
            project_id=str(hit.project_id or ""),
            score=1.0,
            candidates=(
                MatchCandidate(rec=hit, score=1.0, reasons=("exact_session_ref",)),
            ),
        )

    ranked = [
        score_session(r, prompt=prompt, hints=hints) for r in filtered
    ]
    ranked.sort(key=lambda c: c.score, reverse=True)

    if prefer == "oneshot":
        return ResolveResult(
            action="oneshot",
            state="accepted",
            message="Bounded one-shot preferred by hint.",
            project_id=project_id,
            candidates=tuple(ranked[:5]),
            score=ranked[0].score if ranked else 0.0,
        )

    if prefer == "create" or prefer == "persist":
        return ResolveResult(
            action="create",
            state="accepted",
            message="New persist session preferred by hint.",
            project_id=project_id,
            candidates=tuple(ranked[:5]),
        )

    if not ranked:
        # No active session → create persist (Discord-backed) unless oneshot preferred.
        action = "oneshot" if prefer == "oneshot" else "create"
        return ResolveResult(
            action=action,
            state="accepted",
            message="No active session match; open new path.",
            project_id=project_id,
        )

    top = ranked[0]
    strong = [c for c in ranked if c.score >= STRONG_MATCH]
    weakish = [c for c in ranked if c.score >= WEAK_MATCH]

    if len(strong) == 1:
        hit = strong[0]
        busy = bool(busy_fn(int(hit.rec.thread_id))) if callable(busy_fn) else False
        return ResolveResult(
            action="queue" if busy else "resume",
            state="queued" if busy else "accepted",
            message="Strong single session match.",
            session_ref=hit.ref,
            thread_id=int(hit.rec.thread_id),
            project_id=str(hit.rec.project_id or ""),
            score=hit.score,
            candidates=tuple(ranked[:5]),
        )

    if len(strong) > 1 or (len(weakish) > 1 and top.score < STRONG_MATCH):
        return ResolveResult(
            action="clarify",
            state="need_clarification",
            message="Multiple session matches; choose one.",
            project_id=project_id,
            candidates=tuple(ranked[:5]),
            score=top.score,
        )

    if top.score >= WEAK_MATCH and top.score < STRONG_MATCH:
        # Conservative: one weak match still clarifies.
        return ResolveResult(
            action="clarify",
            state="need_clarification",
            message="Weak single match; confirm before resume.",
            project_id=project_id,
            session_ref=top.ref,
            thread_id=int(top.rec.thread_id),
            candidates=tuple(ranked[:5]),
            score=top.score,
        )

    # Very low score → create rather than resume wrongly.
    return ResolveResult(
        action="create",
        state="accepted",
        message="No confident session match; create new persist session.",
        project_id=project_id,
        candidates=tuple(ranked[:5]),
        score=top.score,
    )


def candidates_payload(cands: tuple[MatchCandidate, ...] | list[MatchCandidate]) -> list[dict]:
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
