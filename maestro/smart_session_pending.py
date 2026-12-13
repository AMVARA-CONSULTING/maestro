"""In-memory pending clarify state for Smart Session Resolver (active mode)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field


@dataclass
class ClarifyPending:
    owner_id: int
    request_text: str
    project_id: str | None
    candidate_thread_ids: list[int]
    origin_channel_id: int
    guild_id: int | None
    cursor_model: str | None
    correlation_id: str
    token: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created_at: float = field(default_factory=lambda: time.time())


class ClarifyPendingStore:
    """Keyed by opaque token embedded in Discord button custom_id."""

    def __init__(self, *, ttl_s: float = 900.0) -> None:
        self._ttl_s = max(60.0, float(ttl_s))
        self._by_token: dict[str, ClarifyPending] = {}

    def put(self, pending: ClarifyPending) -> str:
        self._purge()
        token = pending.token or uuid.uuid4().hex[:12]
        pending.token = token
        self._by_token[token] = pending
        return token

    def pop(self, token: str) -> ClarifyPending | None:
        self._purge()
        return self._by_token.pop((token or "").strip(), None)

    def get(self, token: str) -> ClarifyPending | None:
        self._purge()
        return self._by_token.get((token or "").strip())

    def discard(self, token: str) -> None:
        self._by_token.pop((token or "").strip(), None)

    def _purge(self) -> None:
        now = time.time()
        dead = [
            tok
            for tok, p in self._by_token.items()
            if now - p.created_at > self._ttl_s
        ]
        for tok in dead:
            self._by_token.pop(tok, None)
