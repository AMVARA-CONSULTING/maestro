"""Durable VEMA request ledger (JSON under state_dir/vema/)."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class LedgerEntry:
    request_id: str
    client_request_id: str
    owner_id: int
    kind: str
    state: str
    action: str = ""
    prompt: str = ""
    project_id: str = ""
    session_ref: str = ""
    thread_id: int | None = None
    message: str = ""
    created_at: str = ""
    updated_at: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> LedgerEntry:
        thread_raw = raw.get("thread_id")
        thread_id: int | None
        try:
            thread_id = int(thread_raw) if thread_raw is not None else None
        except (TypeError, ValueError):
            thread_id = None
        meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
        return cls(
            request_id=str(raw.get("request_id") or ""),
            client_request_id=str(raw.get("client_request_id") or ""),
            owner_id=int(raw.get("owner_id") or 0),
            kind=str(raw.get("kind") or ""),
            state=str(raw.get("state") or "received"),
            action=str(raw.get("action") or ""),
            prompt=str(raw.get("prompt") or ""),
            project_id=str(raw.get("project_id") or ""),
            session_ref=str(raw.get("session_ref") or ""),
            thread_id=thread_id,
            message=str(raw.get("message") or ""),
            created_at=str(raw.get("created_at") or ""),
            updated_at=str(raw.get("updated_at") or ""),
            meta=dict(meta),
        )


class RequestLedger:
    """Idempotent acknowledgments keyed by (owner_id, client_request_id)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._by_id: dict[str, LedgerEntry] = {}
        self._client_index: dict[str, str] = {}
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self._by_id = {}
            self._client_index = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("vema ledger load failed: %s", e)
            self._by_id = {}
            self._client_index = {}
            return
        items = raw.get("requests") if isinstance(raw, dict) else None
        by_id: dict[str, LedgerEntry] = {}
        client_index: dict[str, str] = {}
        if isinstance(items, dict):
            for _k, v in items.items():
                if not isinstance(v, dict):
                    continue
                try:
                    entry = LedgerEntry.from_dict(v)
                except (TypeError, ValueError) as e:
                    logger.warning("skip bad ledger row: %s", e)
                    continue
                if not entry.request_id:
                    continue
                by_id[entry.request_id] = entry
                if entry.client_request_id:
                    client_index[self._client_key(entry.owner_id, entry.client_request_id)] = (
                        entry.request_id
                    )
        self._by_id = by_id
        self._client_index = client_index

    def save(self) -> None:
        payload = {
            "updated_at": _utc_now(),
            "requests": {k: v.to_dict() for k, v in self._by_id.items()},
        }
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        fd, tmp = tempfile.mkstemp(
            dir=str(self.path.parent),
            prefix=".vema-ledger.",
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
    def _client_key(owner_id: int, client_request_id: str) -> str:
        return f"{int(owner_id)}:{client_request_id.strip()}"

    def get(self, request_id: str) -> LedgerEntry | None:
        return self._by_id.get((request_id or "").strip())

    def find_by_client(
        self, *, owner_id: int, client_request_id: str
    ) -> LedgerEntry | None:
        cid = (client_request_id or "").strip()
        if not cid:
            return None
        rid = self._client_index.get(self._client_key(owner_id, cid))
        if not rid:
            return None
        return self._by_id.get(rid)

    def create(
        self,
        *,
        owner_id: int,
        kind: str,
        state: str = "received",
        client_request_id: str = "",
        prompt: str = "",
        action: str = "",
        project_id: str = "",
        session_ref: str = "",
        thread_id: int | None = None,
        message: str = "",
        meta: dict[str, Any] | None = None,
    ) -> LedgerEntry:
        existing = self.find_by_client(
            owner_id=owner_id, client_request_id=client_request_id
        )
        if existing is not None:
            return existing
        now = _utc_now()
        entry = LedgerEntry(
            request_id=uuid.uuid4().hex,
            client_request_id=(client_request_id or "").strip(),
            owner_id=int(owner_id),
            kind=str(kind),
            state=str(state),
            action=str(action or ""),
            prompt=str(prompt or ""),
            project_id=str(project_id or ""),
            session_ref=str(session_ref or ""),
            thread_id=thread_id,
            message=str(message or ""),
            created_at=now,
            updated_at=now,
            meta=dict(meta or {}),
        )
        self._by_id[entry.request_id] = entry
        if entry.client_request_id:
            self._client_index[
                self._client_key(entry.owner_id, entry.client_request_id)
            ] = entry.request_id
        self.save()
        return entry

    def update(self, request_id: str, **fields: Any) -> LedgerEntry | None:
        entry = self.get(request_id)
        if entry is None:
            return None
        for key, value in fields.items():
            if key in {"request_id", "created_at", "client_request_id", "owner_id"}:
                continue
            if hasattr(entry, key):
                setattr(entry, key, value)
        entry.updated_at = _utc_now()
        self._by_id[entry.request_id] = entry
        self.save()
        return entry
