"""Persistent Discord thread ↔ Cursor chatId mapping."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_session_timestamp(raw: str | None) -> datetime | None:
    """Parse an ISO session timestamp to aware UTC datetime."""
    text = (raw or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class SessionRecord:
    thread_id: int
    cursor_chat_id: str
    workspace: str
    project_id: str
    host: str
    owner_id: int
    parent_channel_id: int
    anchor_message_id: int
    status: str  # active | closed
    created_at: str
    closed_at: str | None = None
    thread_name: str = ""
    #: Redmine issue ids mentioned during the session (for MaestroBot notes).
    mentioned_issue_ids: list[int] | None = None
    #: Agent kind for this thread. ``cursor`` = /ca_persist (Cursor or Ollama via agent-local).
    #: Legacy ``pi`` rows are kept for migrate messaging only (retired).
    agent: str = "cursor"
    #: cursor-agent / agent-local ``--model`` for this thread.
    cursor_model: str = "auto"
    #: Last operator/agent activity (ISO UTC). Used by the daily idle sweep.
    last_activity_at: str = ""
    #: When True, idle TTL sweep never auto-closes this thread.
    perpetual: bool = False

    def activity_timestamp(self) -> datetime | None:
        """Effective activity time (last_activity_at, else created_at)."""
        return parse_session_timestamp(self.last_activity_at) or parse_session_timestamp(
            self.created_at
        )

    def idle_for(self, *, now: datetime | None = None) -> float | None:
        """Seconds since last activity, or None if unknown."""
        stamp = self.activity_timestamp()
        if stamp is None:
            return None
        ref = now or datetime.now(timezone.utc)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=timezone.utc)
        return max(0.0, (ref.astimezone(timezone.utc) - stamp).total_seconds())

    @classmethod
    def from_dict(cls, raw: dict) -> SessionRecord:
        mentioned_raw = raw.get("mentioned_issue_ids") or []
        mentioned: list[int] = []
        if isinstance(mentioned_raw, list):
            for item in mentioned_raw:
                try:
                    n = int(item)
                except (TypeError, ValueError):
                    continue
                if n > 0 and n not in mentioned:
                    mentioned.append(n)
        agent_raw = str(raw.get("agent") or "cursor").strip().casefold()
        if agent_raw not in {"cursor", "pi"}:
            agent_raw = "cursor"
        cursor_model = str(raw.get("cursor_model") or "auto").strip() or "auto"
        created_at = str(raw.get("created_at") or _utc_now())
        last_activity_at = str(raw.get("last_activity_at") or "").strip() or created_at
        perpetual = raw.get("perpetual") is True
        return cls(
            thread_id=int(raw["thread_id"]),
            cursor_chat_id=str(raw["cursor_chat_id"]),
            workspace=str(raw["workspace"]),
            project_id=str(raw.get("project_id") or "none"),
            host=str(raw.get("host") or "lu-zero"),
            owner_id=int(raw["owner_id"]),
            parent_channel_id=int(raw["parent_channel_id"]),
            anchor_message_id=int(raw.get("anchor_message_id") or 0),
            status=str(raw.get("status") or "closed"),
            created_at=created_at,
            closed_at=raw.get("closed_at"),
            thread_name=str(raw.get("thread_name") or ""),
            mentioned_issue_ids=mentioned or None,
            agent=agent_raw,
            cursor_model=cursor_model,
            last_activity_at=last_activity_at,
            perpetual=perpetual,
        )


class SessionStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, SessionRecord] = {}
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self._sessions = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("sessions load failed: %s", e)
            self._sessions = {}
            return
        items = raw.get("sessions") if isinstance(raw, dict) else None
        out: dict[str, SessionRecord] = {}
        if isinstance(items, dict):
            for k, v in items.items():
                if not isinstance(v, dict):
                    continue
                try:
                    rec = SessionRecord.from_dict({**v, "thread_id": int(v.get("thread_id") or k)})
                    out[str(rec.thread_id)] = rec
                except (KeyError, TypeError, ValueError) as e:
                    logger.warning("skip bad session %s: %s", k, e)
        self._sessions = out

    def save(self) -> None:
        payload = {
            "updated_at": _utc_now(),
            "sessions": {k: asdict(v) for k, v in self._sessions.items()},
        }
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        fd, tmp = tempfile.mkstemp(
            dir=str(self.path.parent),
            prefix=".sessions.",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                fp.write(text)
                fp.flush()
                os.fsync(fp.fileno())
            os.replace(tmp, self.path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def get(self, thread_id: int) -> SessionRecord | None:
        return self._sessions.get(str(thread_id))

    def get_active(self, thread_id: int) -> SessionRecord | None:
        rec = self.get(thread_id)
        if rec is None or rec.status != "active":
            return None
        return rec

    def iter_active(self) -> list[SessionRecord]:
        return [r for r in self._sessions.values() if r.status == "active"]

    def iter_all(self) -> list[SessionRecord]:
        """All stored sessions (active and closed)."""
        return list(self._sessions.values())

    def iter_by_status(self, status: str) -> list[SessionRecord]:
        want = (status or "").strip().casefold()
        if not want:
            return self.iter_all()
        if want == "active":
            return self.iter_active()
        return [r for r in self._sessions.values() if str(r.status or "").casefold() == want]

    def upsert(self, rec: SessionRecord) -> None:
        self._sessions[str(rec.thread_id)] = rec
        self.save()

    def close(self, thread_id: int) -> SessionRecord | None:
        rec = self.get(thread_id)
        if rec is None:
            return None
        rec.status = "closed"
        rec.closed_at = _utc_now()
        self._sessions[str(thread_id)] = rec
        self.save()
        return rec

    def update_chat_id(self, thread_id: int, chat_id: str) -> SessionRecord | None:
        rec = self.get(thread_id)
        if rec is None:
            return None
        rec.cursor_chat_id = chat_id
        self._sessions[str(thread_id)] = rec
        self.save()
        return rec

    def update_cursor_model(
        self, thread_id: int, cursor_model: str
    ) -> SessionRecord | None:
        rec = self.get(thread_id)
        if rec is None:
            return None
        mid = (cursor_model or "").strip() or "auto"
        rec.cursor_model = mid
        self._sessions[str(thread_id)] = rec
        self.save()
        return rec

    def set_perpetual(
        self, thread_id: int, perpetual: bool
    ) -> SessionRecord | None:
        """Set or clear the idle-TTL exemption for a session row."""
        rec = self.get(thread_id)
        if rec is None:
            return None
        rec.perpetual = bool(perpetual)
        self._sessions[str(thread_id)] = rec
        self.save()
        return rec

    def toggle_perpetual(self, thread_id: int) -> SessionRecord | None:
        """Flip ``perpetual``. Returns the updated record."""
        rec = self.get(thread_id)
        if rec is None:
            return None
        return self.set_perpetual(thread_id, not bool(rec.perpetual))

    def add_mentioned_issues(
        self, thread_id: int, issue_ids: list[int]
    ) -> SessionRecord | None:
        """Merge Redmine issue ids into the session (deduped, first-seen order)."""
        rec = self.get(thread_id)
        if rec is None or not issue_ids:
            return rec
        current = list(rec.mentioned_issue_ids or [])
        changed = False
        for iid in issue_ids:
            n = int(iid)
            if n <= 0 or n in current:
                continue
            current.append(n)
            changed = True
        if not changed:
            return rec
        rec.mentioned_issue_ids = current
        self._sessions[str(thread_id)] = rec
        self.save()
        return rec

    def touch_activity(self, thread_id: int) -> SessionRecord | None:
        """Bump last_activity_at for an active persist session (idle-sweep clock)."""
        rec = self.get_active(thread_id)
        if rec is None:
            return None
        rec.last_activity_at = _utc_now()
        self._sessions[str(thread_id)] = rec
        self.save()
        return rec

    def list_idle_active(
        self, *, idle_days: int, now: datetime | None = None
    ) -> list[SessionRecord]:
        """Active sessions whose last activity is at least ``idle_days`` ago."""
        if idle_days <= 0:
            return []
        cutoff_s = float(idle_days) * 86400.0
        ref = now or datetime.now(timezone.utc)
        out: list[SessionRecord] = []
        for rec in self.iter_active():
            if rec.perpetual:
                continue
            idle = rec.idle_for(now=ref)
            if idle is None:
                continue
            if idle >= cutoff_s:
                out.append(rec)
        return out