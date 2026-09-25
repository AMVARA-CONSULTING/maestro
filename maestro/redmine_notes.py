"""MaestroBot Redmine journal helpers (notes + issue id extraction)."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass

import aiohttp

logger = logging.getLogger("maestro.redmine")

# KM0 catalog projects: if no per-project redmine_doc_issue_id, use this hub.
KM0_FALLBACK_ISSUE_ID = 7594
KM0_PROJECT_IDS = frozenset(
    {
        "km0-web",
        "km0-mail",
        "km0-auth",
        "opencloud",
        "sunday-updates",
    }
)

# How many leading hex chars of the Cursor chat UUID go in collapse titles.
CURSOR_STAMP_LEN = 8

# Maestro product hub (bot, skills, rules; also close default for project none).
MAESTRO_HUB_ISSUE_ID = 8066

# Global orphan sink for non-maestro projects without a hub / no #issue.
# Overridden at runtime by REDMINE_DEFAULT_ISSUE_ID (Maestro Lost & Found).
MAESTRO_LOST_FOUND_ISSUE_ID = 8077

# Catalog / family hubs. Prefer a work ticket over these when picking one mention.
DOC_HUB_ISSUE_IDS = frozenset(
    {
        MAESTRO_HUB_ISSUE_ID,  # maestro
        7530,  # opencloud
        7529,  # km0-web
        7605,  # km0-mail
        7594,  # KM0 family fallback
        MAESTRO_LOST_FOUND_ISSUE_ID,  # Lost & Found
    }
)

# Session text that means Maestro product work → prefer #8066 over L&F.
_MAESTRO_PRODUCT_RE = re.compile(
    r"(?i)(?:"
    r"\bmaestro\b|"
    r"maestrobot|"
    r"redmine-notes|"
    r"bots/maestro|"
    r"restart[_-]?maestro|"
    r"restart-pending|"
    r"maestro-redmine-notes|"
    r"/restart_maestro\b"
    r")"
)

# #8066, issue 8066, ticket 8066, /issues/8066, redmine…/issues/8066
_ISSUE_ID_RE = re.compile(
    r"(?:"
    r"https?://[^\s]/issues/"
    r"|/(?:issues?)/"
    r"|(?:^|[^\w])(?:#|rm\s*#?|ticket\s+|issue\s+|issues?\s+)"
    r")"
    r"(\d{3,6})\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RedmineConfig:
    url: str
    api_key: str
    default_issue_id: int | None = None

    @property
    def configured(self) -> bool:
        return bool(self.url.strip() and self.api_key.strip())


def load_redmine_config_from_env() -> RedmineConfig:
    url = (os.environ.get("REDMINE_URL") or "").strip().rstrip("/")
    key = (os.environ.get("REDMINE_API_KEY") or "").strip()
    raw_default = (os.environ.get("REDMINE_DEFAULT_ISSUE_ID") or "").strip()
    default_id: int | None = None
    if raw_default.isdigit():
        default_id = int(raw_default)
    elif MAESTRO_LOST_FOUND_ISSUE_ID > 0:
        default_id = MAESTRO_LOST_FOUND_ISSUE_ID
    return RedmineConfig(url=url, api_key=key, default_issue_id=default_id)


def extract_issue_ids(*texts: str) -> list[int]:
    """Return unique Redmine issue ids in first-seen order."""
    seen: set[int] = set()
    out: list[int] = []
    for text in texts:
        if not text:
            continue
        for m in _ISSUE_ID_RE.finditer(text):
            iid = int(m.group(1))
            if iid in seen:
                continue
            seen.add(iid)
            out.append(iid)
    return out


def merge_issue_ids(*groups: list[int] | tuple[int, ...] | None) -> list[int]:
    seen: set[int] = set()
    out: list[int] = []
    for group in groups:
        if not group:
            continue
        for iid in group:
            n = int(iid)
            if n in seen:
                continue
            seen.add(n)
            out.append(n)
    return out


def wrap_collapse(*, title: str, body: str) -> str:
    """Textile collapse wrapper for Redmine journals."""
    t = " ".join((title or "Note").split())
    b = (body or "").strip()
    return f"{{{{collapse({t})\n\n{b}\n\n}}}}"


def cursor_session_stamp(
    cursor_chat_id: str, *, length: int = CURSOR_STAMP_LEN
) -> str:
    """Leading hex chars of the Cursor chat UUID (collapse title stamp).

    Example: ``9b24dbfe-9335-…`` → ``9b24dbfe``. Not the Discord thread HHMM
    and not the Redmine issue id.
    """
    raw = re.sub(r"[^0-9a-fA-F]", "", (cursor_chat_id or "").strip())
    if not raw:
        return "0" * length
    return raw[:length].lower()


_BAD_CLOSE_TOPICS = {
    "session update",
    "session updated",
    "note",
    "update",
    "summary",
    "none",
    "wip",
}
_TITLE_TRAIL = {
    "a",
    "an",
    "and",
    "at",
    "by",
    "for",
    "from",
    "in",
    "into",
    "of",
    "on",
    "the",
    "to",
    "with",
}
_TITLE_LINE_RE = re.compile(r"(?i)^title\s*:\s*(.+?)\s*$")


def collapse_project_label(project_id: str) -> str:
    """Catalog id for a collapse title. Unbound ``none`` is Maestro product."""
    project_s = " ".join((project_id or "").split())
    if not project_s or project_s.casefold() == "none":
        return "maestro"
    return project_s


def clean_close_topic(raw: str, *, max_words: int = 5) -> str:
    """Short English topic. Rejects generic labels such as ``Session update``."""
    text = re.sub(r"[*_`#]", "", raw or "")
    text = " ".join(text.replace("·", " ").split()).strip(" .-:")
    words = [w.strip(".,:;") for w in text.split() if w.strip(".,:;")]
    if not words:
        return ""
    words = words[:max_words]
    while len(words) > 2 and words[-1].casefold() in _TITLE_TRAIL:
        words.pop()
    text = " ".join(words)
    if text.casefold() in _BAD_CLOSE_TOPICS:
        return ""
    if words[0].casefold() == "session" and len(words) > 1 and words[1].casefold() == "update":
        return ""
    if words[0].casefold() == "none":
        return ""
    return text


def split_close_summary(summary: str) -> tuple[str, str]:
    """Split an optional ``Title:`` line from the Discord close summary.

    Returns ``(topic, body)``. Topic is two to five words when the model supplied one,
    otherwise the first words of the first bullet. Body has no title line.
    """
    text = (summary or "").strip()
    if not text:
        return "", ""
    lines = text.splitlines()
    topic = ""
    rest = lines
    match = _TITLE_LINE_RE.match(lines[0].strip())
    if match:
        topic = clean_close_topic(match.group(1))
        rest = lines[1:]
        while rest and not rest[0].strip():
            rest = rest[1:]
    body = "\n".join(rest).strip()
    if not topic:
        topic = _topic_from_summary(body or text)
    return topic, (body if match else text)


def _topic_from_summary(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        stripped = re.sub(r"^(?:[-•*]|\d+\.)\s+", "", stripped)
        topic = clean_close_topic(stripped)
        if topic:
            return topic
    return "Close summary failed"


def collapse_title(
    *,
    topic: str,
    project_id: str,
    cursor_chat_id: str,
) -> str:
    """Build ``Topic · project · <cursor-stamp>`` for Redmine collapse headers.

    Topic is a short problem/fix phrase, never ``Session update``.
    Project is the catalog id, or ``maestro`` when the session is unbound.
    """
    topic_s = clean_close_topic(topic) or _topic_from_summary(topic) or "Close summary failed"
    project_s = collapse_project_label(project_id)
    stamp = cursor_session_stamp(cursor_chat_id)
    return f"{topic_s} · {project_s} · {stamp}"


def resolve_catalog_doc_issue_id(
    *,
    project_id: str,
    redmine_doc_issue_id: int | None,
) -> int | None:
    """Per-project doc ticket, or KM0 fallback #7594 when the project is KM0."""
    if redmine_doc_issue_id is not None and int(redmine_doc_issue_id) > 0:
        return int(redmine_doc_issue_id)
    if project_id.strip().casefold() in KM0_PROJECT_IDS:
        return KM0_FALLBACK_ISSUE_ID
    return None


def resolve_orphan_fallback_issue_id(default_issue_id: int | None) -> int | None:
    """Last-resort Lost & Found ticket when no catalog/mentioned targets exist."""
    if default_issue_id is not None and int(default_issue_id) > 0:
        return int(default_issue_id)
    if MAESTRO_LOST_FOUND_ISSUE_ID > 0:
        return MAESTRO_LOST_FOUND_ISSUE_ID
    return None


def pick_primary_mentioned_issue_id(
    mentioned_issue_ids: list[int] | tuple[int, ...] | None,
) -> int | None:
    """Pick one coherent work ticket from mentions (never fan-out).

    Prefer the first id that is *not* a known doc/hub/L&F ticket.
    If every mention is a hub, use the first mention.
    """
    ids = merge_issue_ids(mentioned_issue_ids)
    if not ids:
        return None
    for iid in ids:
        if iid not in DOC_HUB_ISSUE_IDS:
            return iid
    return ids[0]


def looks_like_maestro_product_work(*texts: str) -> bool:
    """True when session text is about Maestro bot/product (skills, runtime, rules)."""
    blob = "\n".join(t for t in texts if t)
    if not blob.strip():
        return False
    return _MAESTRO_PRODUCT_RE.search(blob) is not None


def resolve_close_note_issue_id(
    *,
    project_id: str,
    redmine_doc_issue_id: int | None,
    mentioned_issue_ids: list[int] | tuple[int, ...] | None,
    default_issue_id: int | None,
    session_summary: str | None = None,
) -> int | None:
    """Single close-note target.

    Hierarchy (exactly one destination):
    1. Catalog project hub (or KM0 fallback #7594)
    2. One primary mentioned work ticket
    3. Maestro product default → #8066 when:
       - catalog project is @maestro@, or
       - catalog project is @none@ (unbound session on Maestro home), or
       - session summary looks like Maestro product work (skills/bot/rules)
    4. Lost & Found (#8077 / REDMINE_DEFAULT_ISSUE_ID) for true orphans
    """
    hub = resolve_catalog_doc_issue_id(
        project_id=project_id,
        redmine_doc_issue_id=redmine_doc_issue_id,
    )
    if hub is not None:
        return hub
    primary = pick_primary_mentioned_issue_id(mentioned_issue_ids)
    if primary is not None:
        return primary
    pid = (project_id or "").strip().casefold()
    if pid == "maestro" or pid == "none":
        return MAESTRO_HUB_ISSUE_ID
    if looks_like_maestro_product_work(session_summary or "", project_id):
        return MAESTRO_HUB_ISSUE_ID
    return resolve_orphan_fallback_issue_id(default_issue_id)


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_MD_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_MD_ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")
_MD_CODE_RE = re.compile(r"`([^`]+)`")
_MD_HEADING_RE = re.compile(r"(?m)^#{1,6}\s+")
_MD_BULLET_RE = re.compile(r"^(\s*)(?:[-•]|\d+\.)\s+(.*)$")


def discord_summary_to_textile_safe(summary: str) -> str:
    """Normalize Discord/Markdown-ish summary into Textile (mid-session style).

    Converts common Markdown to Textile. Keeps ASD-STE100 bullets as a list.
    """
    text = (summary or "").strip()
    if not text:
        return ""
    # [label](url) → "label":url (Textile link); bare URLs stay as text
    text = _MD_LINK_RE.sub(r'"\1":\2', text)
    # Protect **bold** before single-* italic so Textile *strong* is not re-wrapped.
    bold_parts: list[str] = []

    def _hold_bold(m: re.Match[str]) -> str:
        bold_parts.append(m.group(1))
        return f"\x00B{len(bold_parts) - 1}\x00"

    text = _MD_BOLD_RE.sub(_hold_bold, text)
    text = _MD_ITALIC_RE.sub(r"_\1_", text)
    for i, content in enumerate(bold_parts):
        text = text.replace(f"\x00B{i}\x00", f"*{content}*")
    text = _MD_CODE_RE.sub(r"@\1@", text)
    text = _MD_HEADING_RE.sub("h3. ", text)
    out: list[str] = []
    for line in text.splitlines():
        m = _MD_BULLET_RE.match(line)
        if m:
            indent, rest = m.group(1), m.group(2)
            depth = len(indent.replace("\t", "  ")) // 2
            prefix = "*" * max(1, depth + 1)
            out.append(f"{prefix} {rest}")
        else:
            out.append(line)
    return "\n".join(out).strip()


def build_session_close_note(
    *,
    project_id: str,
    host: str,
    issue_id: int,
    thread_name: str,
    cursor_chat_id: str,
    discord_summary: str,
) -> str:
    """Close note in the same Textile / ASD-STE100 style as mid-session notes.

    Keep it short: outcome bullets only when present. No metadata dump, no
    ``<pre>``, no automatic footer, no “closed the session” boilerplate.
    Title stamp carries the Cursor chat id; project id is in the collapse title.
    """
    _ = (issue_id, thread_name)  # signature kept for call-site compatibility
    topic, summary_body = split_close_summary(discord_summary)
    title = collapse_title(
        topic=topic,
        project_id=project_id,
        cursor_chat_id=cursor_chat_id,
    )
    discord_summary = summary_body
    proj = (project_id or "none").strip() or "none"
    host_s = (host or "unknown").strip() or "unknown"
    summary = discord_summary_to_textile_safe(discord_summary)
    if summary:
        # Bullets carry the facts; collapse title already has project + stamp.
        body = summary
    elif proj.casefold() == "none":
        body = f"No material outcome recorded on @{host_s}@."
    else:
        body = f"No material outcome recorded for @{proj}@ on @{host_s}@."
    return wrap_collapse(title=title, body=body)


class RedmineNotesClient:
    """Minimal Redmine REST client for MaestroBot journal notes."""

    def __init__(self, cfg: RedmineConfig, *, timeout: float = 30.0) -> None:
        self.cfg = cfg
        self.timeout = timeout

    def issue_url(self, issue_id: int) -> str:
        return f"{self.cfg.url.rstrip('/')}/issues/{int(issue_id)}"

    async def add_note(self, issue_id: int, notes: str) -> None:
        if not self.cfg.configured:
            raise RuntimeError("Redmine is not configured (REDMINE_URL / REDMINE_API_KEY)")
        url = f"{self.cfg.url.rstrip('/')}/issues/{int(issue_id)}.json"
        payload = {"issue": {"notes": notes}}
        headers = {
            "Content-Type": "application/json",
            "X-Redmine-API-Key": self.cfg.api_key,
        }
        timeout = aiohttp.ClientTimeout(total=self.timeout)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.put(url, json=payload, headers=headers) as resp:
                if resp.status in {200, 204}:
                    return
                body = (await resp.text())[:500]
                raise RuntimeError(
                    f"Redmine PUT issue {issue_id} failed: HTTP {resp.status} {body}"
                )


async def post_session_close_notes(
    *,
    cfg: RedmineConfig,
    issue_ids: list[int],
    project_id: str,
    host: str,
    thread_name: str,
    cursor_chat_id: str,
    discord_summary: str,
) -> list[tuple[int, str | None]]:
    """Post a close note to each issue. Returns (issue_id, error_or_None)."""
    if not cfg.configured or not issue_ids:
        return []
    client = RedmineNotesClient(cfg)
    results: list[tuple[int, str | None]] = []
    for iid in issue_ids:
        note = build_session_close_note(
            project_id=project_id,
            host=host,
            issue_id=iid,
            thread_name=thread_name,
            cursor_chat_id=cursor_chat_id,
            discord_summary=discord_summary,
        )
        try:
            await client.add_note(iid, note)
            results.append((iid, None))
            logger.info("redmine close note ok issue=%s", iid)
        except Exception as e:
            logger.warning("redmine close note failed issue=%s: %s", iid, e)
            results.append((iid, str(e)))
    return results
