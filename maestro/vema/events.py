"""Append-only VEMA event log with sequence cursor (poll API)."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EVENT_CATEGORIES = frozenset(
    {"completed", "failed", "clarify", "status", "notify"}
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class VemaEvent:
    seq: int
    category: str
    owner_id: int
    request_id: str = ""
    message: str = ""
    created_at: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> VemaEvent:
        data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
        return cls(
            seq=int(raw.get("seq") or 0),
            category=str(raw.get("category") or "notify"),
            owner_id=int(raw.get("owner_id") or 0),
            request_id=str(raw.get("request_id") or ""),
            message=str(raw.get("message") or ""),
            created_at=str(raw.get("created_at") or ""),
            data=dict(data),
        )


class EventLog:
    """Persisted sequence log. Dedupes identical (owner, request, category, message)."""

    def __init__(self, path: Path, *, max_events: int = 2000) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_events = max(100, int(max_events))
        self._events: list[VemaEvent] = []
        self._next_seq = 1
        self._dedupe: set[str] = set()
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self._events = []
            self._next_seq = 1
            self._dedupe = set()
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("vema events load failed: %s", e)
            self._events = []
            self._next_seq = 1
            self._dedupe = set()
            return
        rows = raw.get("events") if isinstance(raw, dict) else None
        events: list[VemaEvent] = []
        dedupe: set[str] = set()
        next_seq = 1
        if isinstance(rows, list):
            for item in rows:
                if not isinstance(item, dict):
                    continue
                try:
                    ev = VemaEvent.from_dict(item)
                except (TypeError, ValueError):
                    continue
                events.append(ev)
                dedupe.add(self._dedupe_key(ev))
                next_seq = max(next_seq, int(ev.seq) + 1)
        self._events = events[-self.max_events :]
        self._next_seq = next_seq
        self._dedupe = dedupe

    def save(self) -> None:
        payload = {
            "updated_at": _utc_now(),
            "next_seq": self._next_seq,
            "events": [e.to_dict() for e in self._events],
        }
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        fd, tmp = tempfile.mkstemp(
            dir=str(self.path.parent),
            prefix=".vema-events.",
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

    @staticmethod
    def _dedupe_key(ev: VemaEvent) -> str:
        return (
            f"{ev.owner_id}|{ev.request_id}|{ev.category}|{ev.message.strip().casefold()}"
        )

    def append(
        self,
        *,
        category: str,
        owner_id: int,
        request_id: str = "",
        message: str = "",
        data: dict[str, Any] | None = None,
    ) -> VemaEvent | None:
        cat = (category or "notify").strip().casefold()
        if cat not in EVENT_CATEGORIES:
            cat = "notify"
        draft = VemaEvent(
            seq=self._next_seq,
            category=cat,
            owner_id=int(owner_id),
            request_id=str(request_id or ""),
            message=str(message or ""),
            created_at=_utc_now(),
            data=dict(data or {}),
        )
        key = self._dedupe_key(draft)
        if key in self._dedupe:
            return None
        self._next_seq += 1
        self._events.append(draft)
        self._dedupe.add(key)
        if len(self._events) > self.max_events:
            drop = self._events[: -self.max_events]
            self._events = self._events[-self.max_events :]
            for old in drop:
                self._dedupe.discard(self._dedupe_key(old))
        self.save()
        return draft

    def since(self, after: int, *, owner_id: int, limit: int = 100) -> list[VemaEvent]:
        cursor = max(0, int(after))
        lim = max(1, min(500, int(limit)))
        out: list[VemaEvent] = []
        for ev in self._events:
            if ev.seq <= cursor:
                continue
            if int(ev.owner_id) != int(owner_id):
                continue
            out.append(ev)
            if len(out) >= lim:
                break
        return out
