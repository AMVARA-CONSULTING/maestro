"""Structured persist-session metadata for Smart Session Resolver.

Descriptive only: never overrides project bindings, ownership, or Cursor chat ids.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

_MAX_PURPOSE = 280
_MAX_FOCUS = 280
_MAX_KEYWORDS = 12
_MAX_KEYWORD_LEN = 48

# Agent sidecar (stripped before Discord delivery).
_SIDECAR_RE = re.compile(
    r"<<<MAESTRO_SESSION_SUMMARY>>>\s*(\{.*?\})\s*<<<END_MAESTRO_SESSION_SUMMARY>>>",
    re.DOTALL | re.IGNORECASE,
)

SUMMARY_SIDECAR_INSTRUCTIONS = (
    "After your user-facing reply, if this persist session still lacks a stable "
    "purpose (or the purpose/focus must change), append exactly one metadata "
    "sidecar (never inside the user-visible answer):\n"
    "<<<MAESTRO_SESSION_SUMMARY>>>\n"
    '{"purpose":"…","current_focus":"…","keywords":["…"]}\n'
    "<<<END_MAESTRO_SESSION_SUMMARY>>>\n"
    "Rules: purpose = stable objective (specific, not the Discord title). "
    "current_focus = what you are doing now. keywords = 3–8 concrete tokens "
    "(no generic words like work/project/update). English preferred. "
    "Omit the sidecar on trivial follow-ups when purpose already exists and "
    "focus is unchanged. Never put secrets in the sidecar."
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_text(raw: object, *, limit: int) -> str:
    s = " ".join(str(raw or "").split()).strip()
    if len(s) > limit:
        s = s[:limit].rstrip()
    return s


def _clean_keywords(raw: object) -> list[str]:
    if raw is None:
        return []
    items: list[object]
    if isinstance(raw, str):
        items = [p.strip() for p in raw.split(",") if p.strip()]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        kw = _clean_text(item, limit=_MAX_KEYWORD_LEN).casefold()
        if not kw or kw in seen:
            continue
        # Drop ultra-generic tokens.
        if kw in {"work", "project", "code", "update", "task", "session", "maestro"}:
            continue
        seen.add(kw)
        out.append(kw)
        if len(out) >= _MAX_KEYWORDS:
            break
    return out


@dataclass
class SessionSummary:
    purpose: str = ""
    current_focus: str = ""
    keywords: list[str] = field(default_factory=list)
    updated_at: str = ""

    @property
    def has_purpose(self) -> bool:
        return bool(self.purpose.strip())

    def to_dict(self) -> dict[str, Any]:
        return {
            "purpose": self.purpose,
            "current_focus": self.current_focus,
            "keywords": list(self.keywords),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, raw: object) -> SessionSummary | None:
        """Parse and validate. Returns None if unusable (missing purpose)."""
        if not isinstance(raw, dict):
            return None
        purpose = _clean_text(raw.get("purpose"), limit=_MAX_PURPOSE)
        if not purpose:
            return None
        focus = _clean_text(raw.get("current_focus"), limit=_MAX_FOCUS)
        keywords = _clean_keywords(raw.get("keywords"))
        updated = _clean_text(raw.get("updated_at"), limit=64) or _utc_now()
        return cls(
            purpose=purpose,
            current_focus=focus,
            keywords=keywords,
            updated_at=updated,
        )


def merge_session_summary(
    existing: SessionSummary | None,
    incoming: SessionSummary,
    *,
    allow_purpose_change: bool = False,
) -> SessionSummary:
    """Merge incoming into existing. Purpose is sticky unless allowed to change."""
    if existing is None or not existing.has_purpose:
        return SessionSummary(
            purpose=incoming.purpose,
            current_focus=incoming.current_focus or incoming.purpose,
            keywords=list(incoming.keywords),
            updated_at=incoming.updated_at or _utc_now(),
        )
    purpose = existing.purpose
    if allow_purpose_change and incoming.purpose and incoming.purpose != existing.purpose:
        purpose = incoming.purpose
    focus = incoming.current_focus or existing.current_focus
    keywords = incoming.keywords or list(existing.keywords)
    return SessionSummary(
        purpose=purpose,
        current_focus=focus,
        keywords=keywords,
        updated_at=_utc_now(),
    )


def extract_and_strip_session_summary(text: str) -> tuple[str, SessionSummary | None]:
    """Pull sidecar JSON from agent stdout; return (cleaned_text, summary|None)."""
    raw = text or ""
    match = _SIDECAR_RE.search(raw)
    if not match:
        return raw, None
    summary: SessionSummary | None = None
    blob = match.group(1).strip()
    try:
        parsed = json.loads(blob)
        summary = SessionSummary.from_dict(parsed)
        if summary is None:
            logger.warning("session summary sidecar failed validation")
    except json.JSONDecodeError as e:
        logger.warning("session summary sidecar JSON invalid: %s", e)
    cleaned = (_SIDECAR_RE.sub("", raw)).strip()
    # Collapse excess blank lines left by stripping.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, summary


def summary_asdict_safe(summary: SessionSummary | None) -> dict[str, Any] | None:
    if summary is None or not summary.has_purpose:
        return None
    return asdict(summary)
