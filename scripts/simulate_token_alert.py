#!/usr/bin/env python3
"""Post a simulated Cursor token-exhaustion alert to a Discord channel/thread.

Uses DISCORD_TOKEN from Maestro .env via REST only (no gateway), so the
running Maestro bot is not disconnected. Runs ``cursor-agent status`` for
the account label. Does not spend Cursor model tokens.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from maestro.settings import load_settings  # noqa: E402
from maestro.token_alert import (  # noqa: E402
    fetch_cursor_account,
    format_token_alert_message,
)


def _post_rest(channel_id: int, content: str, token: str) -> None:
    url = f"https://discord.com/api/v10/channels/{channel_id}/messages"
    body = json.dumps({"content": content}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "MaestroTokenAlertSim (lu-zero)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise SystemExit(f"Discord HTTP {e.code}: {detail}") from e
    data = json.loads(raw) if raw else {}
    msg_id = data.get("id", "?")
    print(f"ok: posted simulation message_id={msg_id} channel={channel_id}")


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--channel-id",
        type=int,
        required=True,
        help="Discord channel or thread id to post the simulation into",
    )
    parser.add_argument(
        "--exit-code",
        type=int,
        default=143,
        help="Fake exit code shown in the alert (default 143)",
    )
    args = parser.parse_args()

    token = (os.environ.get("DISCORD_TOKEN") or "").strip()
    if not token:
        print("DISCORD_TOKEN missing", file=sys.stderr)
        return 1

    settings = load_settings()
    account = await fetch_cursor_account(settings.cursor_agent_bin)
    text = format_token_alert_message(
        account=account,
        exit_code=args.exit_code,
        host=settings.local_host,
        simulate=True,
    )
    _post_rest(args.channel_id, text, token)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
