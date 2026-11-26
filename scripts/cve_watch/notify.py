"""Discord fixed notice for CVE watch (Team Maza Maestro home)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# Same authorized home as bastion PoC / Maestro homes[0]
DEFAULT_GUILD_ID = 788074756044750891
DEFAULT_CHANNEL_ID = 1543636451890176040

CVE_ORG_URL = "https://www.cve.org/CVERecord?id={cve_id}"


@dataclass(frozen=True)
class NotifyResult:
    ok: bool
    skipped: bool
    dry_run: bool
    reason: str
    message: str
    message_id: str | None = None
    channel_id: int | None = None


def cve_org_link(cve_id: str) -> str:
    return CVE_ORG_URL.format(cve_id=cve_id)


def format_message(
    cve_id: str,
    *,
    assigner: str | None = None,
    cvss_score: str | None = None,
    cvss_severity: str | None = None,
) -> str:
    """Discord markdown: CVE id is the clickable link; optional CNA + CVSS.

    Example:
    ``New vulnerability detected: PostgreSQL [CVE-2026-1](https://www.cve.org/…) · CVSS 5.9 MEDIUM``
    """
    link = f"[{cve_id}]({cve_org_link(cve_id)})"
    parts = ["New vulnerability detected:"]
    label = (assigner or "").strip()
    if label:
        parts.append(label)
    parts.append(link)
    score = (cvss_score or "").strip()
    sev = (cvss_severity or "").strip().upper()
    if score:
        cvss_bit = f"CVSS {score}"
        if sev:
            cvss_bit = f"{cvss_bit} {sev}"
        parts.append(f"· {cvss_bit}")
    return " ".join(parts)


def _load_discord_token(repo_root: Path) -> str:
    token = (os.environ.get("DISCORD_TOKEN") or "").strip()
    if token:
        return token
    env_path = repo_root / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "DISCORD_TOKEN":
                return v.strip().strip("'").strip('"')
    return ""


def _homes_authorize(repo_root: Path, guild_id: int, channel_id: int) -> tuple[bool, str]:
    """Authorize against Maestro config.json homes[] without importing maestro."""
    cfg_path = repo_root / "config.json"
    if not cfg_path.is_file():
        return False, "config.json missing"
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f"config.json unreadable: {e}"
    discord = raw.get("discord") if isinstance(raw, dict) else None
    homes = (discord or {}).get("homes") if isinstance(discord, dict) else None
    if not isinstance(homes, list) or not homes:
        # legacy flat ids
        if isinstance(discord, dict):
            g = int(discord.get("guild_id") or 0)
            c = int(discord.get("channel_id") or 0)
            if g == guild_id and c == channel_id:
                return True, "ok"
        return False, "no homes configured"
    for home in homes:
        if not isinstance(home, dict):
            continue
        if int(home.get("guild_id") or 0) == guild_id and int(
            home.get("channel_id") or 0
        ) == channel_id:
            return True, "ok"
    return False, f"guild/channel {guild_id}/{channel_id} not in homes"


def post_cve_notice(
    cve_id: str,
    *,
    repo_root: Path,
    dry_run: bool = True,
    assigner: str | None = None,
    cvss_score: str | None = None,
    cvss_severity: str | None = None,
    guild_id: int = DEFAULT_GUILD_ID,
    channel_id: int = DEFAULT_CHANNEL_ID,
) -> NotifyResult:
    message = format_message(
        cve_id,
        assigner=assigner,
        cvss_score=cvss_score,
        cvss_severity=cvss_severity,
    )
    ok_auth, reason = _homes_authorize(repo_root, guild_id, channel_id)
    if not ok_auth:
        return NotifyResult(
            ok=False,
            skipped=True,
            dry_run=dry_run,
            reason=reason,
            message=message,
            channel_id=channel_id,
        )

    if dry_run:
        return NotifyResult(
            ok=True,
            skipped=False,
            dry_run=True,
            reason="dry-run (not sent)",
            message=message,
            channel_id=channel_id,
        )

    token = _load_discord_token(repo_root)
    if not token:
        return NotifyResult(
            ok=False,
            skipped=True,
            dry_run=False,
            reason="DISCORD_TOKEN missing",
            message=message,
            channel_id=channel_id,
        )

    url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
    body = json.dumps({"content": message[:1900]}).encode("utf-8")
    headers = {
        "Authorization": f"Bot {token}",
        "Content-Type": "application/json",
        "User-Agent": "MaestroCveWatchPhaseA (lu-zero)",
    }

    import time

    raw = ""
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            if e.code == 429 and attempt + 1 < 3:
                wait = 1.0
                try:
                    wait = float(json.loads(detail).get("retry_after") or 1.0)
                except (ValueError, TypeError, json.JSONDecodeError):
                    ra = e.headers.get("Retry-After") if e.headers else None
                    if ra:
                        try:
                            wait = float(ra)
                        except ValueError:
                            pass
                time.sleep(min(10.0, max(0.4, wait + 0.05)))
                continue
            return NotifyResult(
                ok=False,
                skipped=False,
                dry_run=False,
                reason=f"Discord HTTP {e.code}: {detail}",
                message=message,
                channel_id=channel_id,
            )
        except OSError as e:
            return NotifyResult(
                ok=False,
                skipped=False,
                dry_run=False,
                reason=f"Discord transport error: {e}",
                message=message,
                channel_id=channel_id,
            )

    data = json.loads(raw) if raw else {}
    return NotifyResult(
        ok=True,
        skipped=False,
        dry_run=False,
        reason="posted",
        message=message,
        message_id=str(data.get("id") or "") or None,
        channel_id=channel_id,
    )
