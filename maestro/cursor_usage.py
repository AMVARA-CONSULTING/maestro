"""Fetch Cursor Ultra/Pro usage for Discord /ca_usage (no LLM).

Uses the local ``scripts/cursor-usage`` helper (undocumented api2 session API)
plus ``cursor-agent status`` for the logged-in email.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from maestro.token_alert import fetch_cursor_account

logger = logging.getLogger(__name__)

DEFAULT_CURSOR_USAGE_BIN = Path("/root/bots/maestro/scripts/cursor-usage")


@dataclass(frozen=True)
class CursorUsageSnapshot:
    account: str
    line: str
    membership_type: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.line)


def format_ca_usage_message(snap: CursorUsageSnapshot) -> str:
    """Discord-safe one-block reply. Never includes tokens."""
    if snap.error:
        acct = snap.account or "unknown"
        return f"**Cursor usage** · `{acct}`\nerror: {snap.error}"
    tier = f" · {snap.membership_type}" if snap.membership_type else ""
    return f"**Cursor usage** · `{snap.account}`{tier}\n{snap.line}"


async def fetch_cursor_usage_snapshot(
    *,
    cursor_agent_bin: str,
    usage_bin: str | Path,
    timeout_seconds: float = 25.0,
) -> CursorUsageSnapshot:
    """Run cursor-usage --json and cursor-agent status in parallel."""
    usage_path = Path(usage_bin).expanduser()
    account_task = asyncio.create_task(
        fetch_cursor_account(cursor_agent_bin, timeout_seconds=timeout_seconds)
    )
    usage_task = asyncio.create_task(
        _run_cursor_usage_json(usage_path, timeout_seconds=timeout_seconds)
    )
    account, usage_result = await asyncio.gather(account_task, usage_task)
    if isinstance(usage_result, str):
        return CursorUsageSnapshot(account=account, line="", error=usage_result)
    line = str(usage_result.get("line") or "").strip()
    norm = usage_result.get("normalized") or {}
    membership = None
    if isinstance(norm, dict):
        raw = norm.get("membership_type")
        if isinstance(raw, str) and raw.strip():
            membership = raw.strip()
    if not line:
        return CursorUsageSnapshot(
            account=account,
            line="",
            membership_type=membership,
            error="empty usage line",
        )
    return CursorUsageSnapshot(
        account=account,
        line=line,
        membership_type=membership,
    )


async def _run_cursor_usage_json(
    usage_bin: Path,
    *,
    timeout_seconds: float,
) -> dict | str:
    if not usage_bin.is_file():
        return f"missing script `{usage_bin}`"
    try:
        proc = await asyncio.create_subprocess_exec(
            str(usage_bin),
            "--json",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as e:
        logger.warning("cursor-usage spawn failed: %s", e)
        return f"spawn failed: {e}"
    try:
        stdout_b, stderr_b = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout_seconds,
        )
    except TimeoutError:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        return "timed out"
    out = stdout_b.decode("utf-8", errors="replace")
    err = stderr_b.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        detail = err or out.strip() or f"exit {proc.returncode}"
        logger.warning("cursor-usage failed: %s", detail[:300])
        return detail[:300]
    try:
        data = json.loads(out)
    except json.JSONDecodeError as e:
        return f"invalid JSON: {e}"
    if not isinstance(data, dict):
        return "unexpected JSON root"
    return data
