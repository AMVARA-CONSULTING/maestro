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

# Keep the model resident between NL resolves (reduces multi-second cold loads).
_KEEP_ALIVE = "15m"
_NUM_PREDICT = 192
_WARM_TTL_S = 600.0
_last_warm_mono: float = 0.0
_last_warm_model: str = ""

_SYSTEM = (
    "You are Maestro's session router. Output one JSON object only. "
    "No markdown fences. No prose outside JSON."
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
        "General principles:\n"
        "- The operator may be unaware that a matching session already exists. "
        "Wording that sounds like starting fresh does NOT by itself mean create. "
        "Always check whether the requested work belongs to an existing candidate "
        "by purpose/focus/keywords/project meaning.\n"
        "- resume: exactly one candidate clearly continues the same work/topic.\n"
        "- create: the request is explicitly different work, or no purposeful "
        "candidate fits.\n"
        "- clarify: two or more purposeful candidates are plausible, or the match "
        "is unclear. Prefer clarify over a wrong resume.\n"
        "- Same project_id does not mean same session (distinct tasks share projects).\n"
        "- Distinct catalog meanings must not be collapsed "
        "(example families: the-lab vs moon vs outreach/octopus).\n"
        "- Never invent session_ref values; only use session_ref from candidates.\n"
        "- Never resume a candidate whose purpose is '(no purpose yet)' or empty; "
        "use create, or clarify among purposeful candidates only.\n"
        "- reason must be short English.\n\n"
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
    return ResolveDecision(
        decision="create",
        session_ref=None,
        reason=reason or "gemma_create",
        candidates=tuple(candidates),
    )


async def ensure_gemma_ready(
    *,
    base_url: str,
    model: str,
    timeout_s: float = 60.0,
    force: bool = False,
) -> tuple[bool, float]:
    """Load/warm gemma4 into memory (cold load can exceed resolve timeout)."""
    global _last_warm_mono, _last_warm_model
    started = time.monotonic()
    if (
        not force
        and _last_warm_model == model
        and (started - _last_warm_mono) < _WARM_TTL_S
    ):
        return True, 0.0
    url = f"{base_url.rstrip('/')}/api/chat"
    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": _KEEP_ALIVE,
        "options": {"temperature": 0, "num_predict": 8},
        "messages": [
            {"role": "user", "content": 'Reply with JSON only: {"ok":true}'},
        ],
    }
    try:
        timeout = aiohttp.ClientTimeout(total=max(15.0, float(timeout_s)))
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=payload) as resp:
                body = await resp.text()
                ok = resp.status < 400
                if not ok:
                    logger.warning(
                        "gemma warm HTTP %s: %s", resp.status, body[:200]
                    )
                else:
                    _last_warm_mono = time.monotonic()
                    _last_warm_model = model
                return ok, time.monotonic() - started
    except Exception as e:
        logger.warning(
            "gemma warm failed: %s: %s", type(e).__name__, e or repr(e)
        )
        return False, time.monotonic() - started


async def _gemma_chat_once(
    *,
    base_url: str,
    model: str,
    prompt: str,
    timeout_s: float,
) -> tuple[str, dict[str, Any] | None]:
    url = f"{base_url.rstrip('/')}/api/chat"
    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "format": "json",
        "think": False,
        "keep_alive": _KEEP_ALIVE,
        "options": {
            "temperature": 0,
            "top_p": 0.9,
            "top_k": 20,
            "num_predict": _NUM_PREDICT,
        },
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": prompt},
        ],
    }
    timeout = aiohttp.ClientTimeout(total=max(8.0, float(timeout_s)))
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, json=payload) as resp:
            body = await resp.text()
            if resp.status >= 400:
                logger.warning(
                    "gemma resolve HTTP %s: %s", resp.status, body[:300]
                )
                return body[:500], None
            data = json.loads(body)
    msg = data.get("message") if isinstance(data, dict) else None
    if isinstance(msg, dict):
        raw = str(msg.get("content") or "")
        thinking = str(msg.get("thinking") or msg.get("reasoning") or "")
        if thinking:
            logger.info(
                "gemma resolve ignored thinking_len=%s eval=%s",
                len(thinking),
                data.get("eval_count"),
            )
        return raw, data if isinstance(data, dict) else None
    return body, data if isinstance(data, dict) else None


async def gemma_resolve(
    *,
    request_text: str,
    candidates: list[SessionCandidate],
    base_url: str,
    api_key: str,
    model: str,
    timeout_s: float = 20.0,
) -> tuple[ResolveDecision | None, float, str]:
    """Return (decision|None, latency_s, raw_text).

    Uses Ollama native ``/api/chat`` with ``format=json`` and ``think=false``.
    The OpenAI-compat ``/v1/chat/completions`` path for gemma4 often fills a
    ``reasoning`` channel and times out with empty ``content``.
    Cold loads are warmed once; one retry follows a first timeout/empty.
    """
    _ = api_key  # unused for native Ollama chat; kept for call-site compatibility
    started = time.monotonic()
    prompt = build_router_user_prompt(
        request_text=request_text, candidates=candidates
    )
    warm_ok, warm_s = await ensure_gemma_ready(
        base_url=base_url,
        model=model,
        timeout_s=max(45.0, float(timeout_s) * 2.0),
    )
    if warm_s > 2.0:
        logger.info("gemma warm ok=%s latency_s=%.3f", warm_ok, warm_s)

    raw = ""
    for attempt in (1, 2):
        try:
            raw, data = await _gemma_chat_once(
                base_url=base_url,
                model=model,
                prompt=prompt,
                timeout_s=timeout_s,
            )
            if data is not None:
                logger.info(
                    "gemma resolve ok model=%s attempt=%s latency_s=%.3f "
                    "eval=%s prompt_eval=%s content_len=%s",
                    model,
                    attempt,
                    time.monotonic() - started,
                    data.get("eval_count"),
                    data.get("prompt_eval_count"),
                    len(raw),
                )
            if raw.strip():
                break
            logger.warning("gemma resolve empty content attempt=%s", attempt)
            # Empty after a presumed-warm model: force re-warm once.
            if attempt == 1:
                await ensure_gemma_ready(
                    base_url=base_url,
                    model=model,
                    timeout_s=max(45.0, float(timeout_s) * 2.0),
                    force=True,
                )
        except Exception as e:
            err = f"{type(e).__name__}: {e or repr(e)}"
            logger.warning(
                "gemma resolve failed attempt=%s: %s", attempt, err
            )
            raw = err
            if attempt == 1:
                await ensure_gemma_ready(
                    base_url=base_url,
                    model=model,
                    timeout_s=max(45.0, float(timeout_s) * 2.0),
                    force=True,
                )
                continue
            return None, time.monotonic() - started, raw[:2000]
    decision = parse_router_json(raw, candidates=candidates)
    if decision is None and raw:
        logger.warning("gemma resolve unparseable content=%r", raw[:300])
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
