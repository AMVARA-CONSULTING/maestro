"""Discord connect notice via Maestro home authorization + Bot REST post."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass

from maestro.bastion.config import BastionConfig
from maestro.settings import Settings, load_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NotifyResult:
    ok: bool
    skipped: bool
    reason: str
    channel_id: int | None = None
    message_id: str | None = None


def resolve_authorized_channel(
    cfg: BastionConfig, settings: Settings | None = None
) -> tuple[int | None, str]:
    """Return channel id only if guild/channel match a configured home.

    Does not add or modify allowlists. Unknown / mismatch → skip.
    """
    settings = settings or load_settings()
    home = settings.home_for_guild(cfg.notify_guild_id)
    if home is None:
        return None, (
            f"notify guild {cfg.notify_guild_id} is not a configured Maestro home"
        )
    if int(home.channel_id) != int(cfg.notify_channel_id):
        return None, (
            f"notify channel {cfg.notify_channel_id} does not match home "
            f"{home.channel_id} for guild {cfg.notify_guild_id}"
        )
    if not settings.is_maestro_channel(cfg.notify_channel_id):
        return None, f"channel {cfg.notify_channel_id} is not in settings.homes"
    return int(cfg.notify_channel_id), "ok"


def post_connect_notice(
    cfg: BastionConfig,
    *,
    settings: Settings | None = None,
    text: str | None = None,
) -> NotifyResult:
    """Post the fixed connect string to the authorized home channel once.

    Reuses the same destination rules as schedule ``discord_post`` (home channel).
    Uses Bot REST so ForceCommand does not need the Discord gateway.
    """
    settings = settings or load_settings()
    channel_id, reason = resolve_authorized_channel(cfg, settings)
    if channel_id is None:
        logger.warning("bastion notify skipped: %s", reason)
        return NotifyResult(ok=False, skipped=True, reason=reason)

    token = (cfg.discord_token or settings.token or "").strip()
    if not token:
        return NotifyResult(
            ok=False,
            skipped=True,
            reason="DISCORD_TOKEN missing",
            channel_id=channel_id,
        )

    body_text = (text if text is not None else cfg.connect_message).strip()
    if not body_text:
        return NotifyResult(
            ok=False,
            skipped=True,
            reason="empty notify text",
            channel_id=channel_id,
        )

    url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
    payload = json.dumps({"content": body_text[:1900]}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "MaestroBastionPoC (lu-zero)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        reason = f"Discord HTTP {e.code}: {detail}"
        logger.warning("bastion notify failed: %s", reason)
        return NotifyResult(
            ok=False, skipped=False, reason=reason, channel_id=channel_id
        )
    except OSError as e:
        reason = f"Discord transport error: {e}"
        logger.warning("bastion notify failed: %s", reason)
        return NotifyResult(
            ok=False, skipped=False, reason=reason, channel_id=channel_id
        )

    data = json.loads(raw) if raw else {}
    msg_id = str(data.get("id") or "") or None
    return NotifyResult(
        ok=True,
        skipped=False,
        reason="posted",
        channel_id=channel_id,
        message_id=msg_id,
    )
