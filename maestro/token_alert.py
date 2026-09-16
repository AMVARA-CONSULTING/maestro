"""Detect cursor-agent token/usage exhaustion and format Discord alerts (no AI)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from maestro.cursor_agent import CursorAgentResult, resolve_cursor_agent_bin
from maestro.settings import LUIPY_DISCORD_ID

logger = logging.getLogger(__name__)

# Default cooldown between home-channel pings (seconds).
DEFAULT_COOLDOWN_SECONDS = 1800

# Text signals from cursor-agent / Cursor API when usage is exhausted.
# Tunable when a real failure sample is captured under data/cursor-agent/.
_TOKEN_EXHAUSTED_RES: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"out of\s+(?:tokens?|credits?|usage|quota)",
        r"(?:tokens?|credits?|usage|quota)\s+(?:exhausted|depleted|exceeded)",
        r"usage\s+limit",
        r"spend\s+limit",
        r"quota\s+exceeded",
        r"insufficient\s+(?:tokens?|credits?|quota)",
        r"payment\s+required",
        r"resource[_\s-]?exhausted",
        r"you(?:['’]ve| have)\s+used\s+(?:up\s+)?(?:all\s+)?your",
        r"used\s+up\s+(?:your|all)",
        r"no\s+(?:remaining\s+)?(?:fast\s+)?requests?",
        r"billing\s+(?:limit|issue|error|required)",
        r"free\s+(?:tier\s+)?(?:limit|quota)",
        r"plan\s+limit\s+reached",
        r"upgrade\s+your\s+(?:plan|subscription).*limit",
    )
)

_LOGGED_IN_AS_RE = re.compile(
    r"logged\s+in\s+as\s+([^\s\n\r]+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TokenAlertDecision:
    """Classifier outcome for one cursor-agent run."""

    exhausted: bool
    reason: str = ""


def combined_agent_text(result: CursorAgentResult) -> str:
    return f"{result.stdout or ''}\n{result.stderr or ''}"


def classify_token_exhaustion(
    result: CursorAgentResult,
    *,
    cancelled: bool = False,
) -> TokenAlertDecision:
    """Pure classifier: stdout/stderr patterns. Exit code alone is not enough."""
    if cancelled or result.ok:
        return TokenAlertDecision(False, "ok_or_cancelled")
    text = combined_agent_text(result)
    for pat in _TOKEN_EXHAUSTED_RES:
        if pat.search(text):
            return TokenAlertDecision(True, f"text:{pat.pattern}")
    return TokenAlertDecision(False, "no_match")


def parse_cursor_status_account(status_output: str) -> str:
    """Extract account label from ``cursor-agent status`` / ``whoami`` text."""
    text = (status_output or "").strip()
    if not text:
        return "unknown"
    match = _LOGGED_IN_AS_RE.search(text)
    if match:
        return match.group(1).strip().rstrip(".")
    # Fallback: first non-empty line, trimmed.
    for line in text.splitlines():
        line = line.strip().lstrip("✓•- ").strip()
        if line:
            return line[:120]
    return "unknown"


async def fetch_cursor_account(bin_path: str, *, timeout_seconds: float = 20.0) -> str:
    """Run ``cursor-agent status`` (script-only) and return the account name."""
    binary = resolve_cursor_agent_bin(bin_path)
    try:
        proc = await asyncio.create_subprocess_exec(
            binary,
            "status",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as e:
        logger.warning("cursor-agent status spawn failed: %s", e)
        return "unknown"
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
        logger.warning("cursor-agent status timed out")
        return "unknown"
    out = stdout_b.decode("utf-8", errors="replace")
    err = stderr_b.decode("utf-8", errors="replace")
    account = parse_cursor_status_account(out or err)
    logger.info(
        "cursor-agent status exit=%s account=%s",
        proc.returncode,
        account,
    )
    return account


def format_token_alert_message(
    *,
    account: str,
    exit_code: int,
    host: str,
    simulate: bool = False,
) -> str:
    """English Discord alert mentioning Luipy. No secrets beyond account email."""
    prefix = "**[SIMULATION]** " if simulate else ""
    return (
        f"<@{LUIPY_DISCORD_ID}> {prefix}"
        f"Cursor account is out of tokens / usage.\n"
        f"Account: `{account}` · exit `{exit_code}` · host `{host}`"
    )


class TokenAlertCooldown:
    """Persist last home-channel alert time under state_dir."""

    def __init__(
        self,
        state_dir: Path,
        *,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
    ) -> None:
        self.path = Path(state_dir) / "token_alert_state.json"
        self.cooldown_seconds = float(cooldown_seconds)

    def _load(self) -> dict:
        if not self.path.is_file():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def seconds_since_last(self) -> float | None:
        data = self._load()
        ts = data.get("last_alert_unix")
        if ts is None:
            return None
        try:
            return max(0.0, time.time() - float(ts))
        except (TypeError, ValueError):
            return None

    def allow(self) -> bool:
        age = self.seconds_since_last()
        if age is None:
            return True
        return age >= self.cooldown_seconds

    def mark_sent(self) -> None:
        now = datetime.now(timezone.utc)
        self._save(
            {
                "last_alert_unix": time.time(),
                "last_alert_utc": now.isoformat(),
            }
        )
