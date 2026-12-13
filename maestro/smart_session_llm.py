"""Gemma 4 + Cursor ephemeral helpers for Smart Session Resolver."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import aiohttp

from maestro.smart_session import ResolveDecision, SessionCandidate

logger = logging.getLogger(__name__)

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)

_SYSTEM = (
    "You are Maestro's session router. Choose exactly one decision for where "
    "an operator request should go. Reply with JSON only, no markdown."
)


def _candidate_payload(cands: list[SessionCandidate]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in cands:
        out.append(
            {
                "session_ref": c.session_ref,
                "project_id": c.project_id,
                "purpose": c.purpose or "(no purpose yet)",
                "current_focus": c.current_focus or "",
                "keywords": list(c.keywords),
                "last_activity_at": c.last_activity_at,
                "rank_score": round(c.score, 3),
            }
        )
    return out


def build_router_user_prompt(*, request_text: str, candidates: list[SessionCandidate]) -> str:
    return (
        "Decide resume | create | clarify for this operator request.\n"
        "Rules:\n"
        "- resume only if one supplied candidate clearly continues the same work.\n"
        "- create if the request is new persistent work with no fitting session.\n"
        "- clarify if two or more candidates are plausible, or continuation is unclear.\n"
        "- Never invent session_ref values; only use session_ref from candidates.\n"
        "- Same project does not mean same session.\n"
        "- Prefer clarify over a wrong resume.\n"
        "- Never resume a candidate whose purpose is '(no purpose yet)' or empty; "
        "choose create (or clarify among purposeful candidates only).\n\n"
        f"REQUEST:\n{request_text.strip()}\n\n"
        f"CANDIDATES:\n{json.dumps(_candidate_payload(candidates), ensure_ascii=False)}\n\n"
        "JSON schema:\n"
        '{"decision":"resume|create|clarify","session_ref":string|null,'
        '"candidate_refs":[string],"reason":"short english"}\n'
    )


def parse_router_json(
    raw: str,
    *,
    candidates: list[SessionCandidate],
) -> ResolveDecision | None:
    text = (raw or "").strip()
    if not text:
        return None
    # Strip fences if present.
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    match = _JSON_RE.search(text)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    decision = str(data.get("decision") or "").strip().casefold()
    if decision not in {"resume", "create", "clarify"}:
        return None
    by_ref = {c.session_ref: c for c in candidates}
    session_ref = data.get("session_ref")
    if session_ref is not None:
        session_ref = str(session_ref).strip() or None
    cand_refs_raw = data.get("candidate_refs") or []
    cand_refs: list[str] = []
    if isinstance(cand_refs_raw, list):
        for item in cand_refs_raw:
            s = str(item).strip()
            if s and s in by_ref and s not in cand_refs:
                cand_refs.append(s)
    reason = str(data.get("reason") or "").strip()[:240]

    if decision == "resume":
        if not session_ref or session_ref not in by_ref:
            return None
        hit = by_ref[session_ref]
        return ResolveDecision(
            decision="resume",
            session_ref=session_ref,
            thread_id=hit.thread_id,
            reason=reason or "gemma_resume",
            candidates=tuple(candidates),
        )
    if decision == "clarify":
        refs = cand_refs
        if session_ref and session_ref in by_ref and session_ref not in refs:
            refs = [session_ref, *refs]
        if not refs:
            refs = [c.session_ref for c in candidates[:3]]
        return ResolveDecision(
            decision="clarify",
            session_ref=None,
            candidate_refs=tuple(refs[:5]),
            reason=reason or "gemma_clarify",
            candidates=tuple(candidates),
        )
    # create
    return ResolveDecision(
        decision="create",
        session_ref=None,
        reason=reason or "gemma_create",
        candidates=tuple(candidates),
    )


async def gemma_resolve(
    *,
    request_text: str,
    candidates: list[SessionCandidate],
    base_url: str,
    api_key: str,
    model: str,
    timeout_s: float = 25.0,
) -> tuple[ResolveDecision | None, float, str]:
    """Return (decision|None, latency_s, raw_text)."""
    started = time.monotonic()
    prompt = build_router_user_prompt(
        request_text=request_text, candidates=candidates
    )
    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key or 'ollama'}",
    }
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": prompt},
        ],
    }
    raw = ""
    try:
        timeout = aiohttp.ClientTimeout(total=max(5.0, float(timeout_s)))
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=payload, headers=headers) as resp:
                body = await resp.text()
                if resp.status >= 400:
                    logger.warning(
                        "gemma resolve HTTP %s: %s", resp.status, body[:300]
                    )
                    return None, time.monotonic() - started, body[:500]
                data = json.loads(body)
        choices = data.get("choices") or []
        if choices:
            raw = str((choices[0].get("message") or {}).get("content") or "")
        else:
            raw = body
    except Exception as e:
        logger.warning("gemma resolve failed: %s", e)
        return None, time.monotonic() - started, str(e)
    decision = parse_router_json(raw, candidates=candidates)
    return decision, time.monotonic() - started, raw[:2000]


CURSOR_FALLBACK_PROMPT = (
    "You are Maestro's session-router fallback. Output JSON only.\n"
    "Do not run tools. Do not modify files. Do not answer the operator request.\n"
)


async def cursor_resolve_via_agent(
    *,
    call_agent,
    request_text: str,
    candidates: list[SessionCandidate],
) -> tuple[ResolveDecision | None, float, str]:
    """call_agent(user_request:str) -> object with .stdout / .ok / .exit_code."""
    started = time.monotonic()
    prompt = (
        CURSOR_FALLBACK_PROMPT
        + "\n"
        + build_router_user_prompt(
            request_text=request_text, candidates=candidates
        )
    )
    try:
        result = await call_agent(prompt)
    except Exception as e:
        logger.warning("cursor fallback failed: %s", e)
        return None, time.monotonic() - started, str(e)
    raw = ""
    if result is not None:
        raw = str(getattr(result, "stdout", "") or "")
    decision = parse_router_json(raw, candidates=candidates)
    return decision, time.monotonic() - started, raw[:2000]
