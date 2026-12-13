"""Lifecycle hooks: VEMA → Discord-backed /ca and /ca_persist paths."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LifecycleResult:
    ok: bool
    state: str
    message: str
    thread_id: int | None = None
    session_ref: str = ""
    meta: dict[str, Any] | None = None


class LifecycleHooks(Protocol):
    async def resume_or_queue(
        self,
        *,
        owner_id: int,
        thread_id: int,
        prompt: str,
        request_id: str = "",
    ) -> LifecycleResult: ...

    async def create_persist(
        self,
        *,
        owner_id: int,
        prompt: str,
        project_id: str = "",
        request_id: str = "",
    ) -> LifecycleResult: ...

    async def run_oneshot(
        self,
        *,
        owner_id: int,
        prompt: str,
        project_id: str = "",
        request_id: str = "",
    ) -> LifecycleResult: ...


ResumeFn = Callable[..., Awaitable[LifecycleResult]]
CreateFn = Callable[..., Awaitable[LifecycleResult]]
OneshotFn = Callable[..., Awaitable[LifecycleResult]]


@dataclass
class CallableLifecycle:
    """Adapter that holds async callables bound to MaestroBot methods."""

    resume_fn: ResumeFn
    create_fn: CreateFn
    oneshot_fn: OneshotFn

    async def resume_or_queue(
        self,
        *,
        owner_id: int,
        thread_id: int,
        prompt: str,
        request_id: str = "",
    ) -> LifecycleResult:
        return await self.resume_fn(
            owner_id=owner_id,
            thread_id=thread_id,
            prompt=prompt,
            request_id=request_id,
        )

    async def create_persist(
        self,
        *,
        owner_id: int,
        prompt: str,
        project_id: str = "",
        request_id: str = "",
    ) -> LifecycleResult:
        return await self.create_fn(
            owner_id=owner_id,
            prompt=prompt,
            project_id=project_id,
            request_id=request_id,
        )

    async def run_oneshot(
        self,
        *,
        owner_id: int,
        prompt: str,
        project_id: str = "",
        request_id: str = "",
    ) -> LifecycleResult:
        return await self.oneshot_fn(
            owner_id=owner_id,
            prompt=prompt,
            project_id=project_id,
            request_id=request_id,
        )
