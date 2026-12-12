"""Bearer token → Discord owner_id mapping for VEMA HTTP."""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass


@dataclass(frozen=True)
class VemaPrincipal:
    owner_id: int
    label: str = ""


class VemaAuth:
    """Single shared token mapped to one operator (v1)."""

    def __init__(self, *, token: str, owner_id: int, label: str = "operator") -> None:
        self._token = (token or "").strip()
        self._owner_id = int(owner_id)
        self._label = label

    @property
    def configured(self) -> bool:
        return bool(self._token) and self._owner_id > 0

    def authenticate(self, authorization: str | None) -> VemaPrincipal | None:
        if not self.configured:
            return None
        raw = (authorization or "").strip()
        if not raw.lower().startswith("bearer "):
            return None
        presented = raw[7:].strip()
        if not presented:
            return None
        if not hmac.compare_digest(presented, self._token):
            return None
        return VemaPrincipal(owner_id=self._owner_id, label=self._label)


def generate_token() -> str:
    return secrets.token_urlsafe(32)
