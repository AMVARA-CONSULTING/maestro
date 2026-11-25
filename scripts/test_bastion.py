#!/usr/bin/env python3
"""Unit tests for Maestro bastion PoC (no live PC required)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.bastion.config import (  # noqa: E402
    DEFAULT_NOTIFY_CHANNEL_ID,
    DEFAULT_NOTIFY_GUILD_ID,
    BastionConfig,
)
from maestro.bastion.lock import SessionLock  # noqa: E402
from maestro.bastion.notify import (  # noqa: E402
    post_connect_notice,
    resolve_authorized_channel,
)
from maestro.settings import DiscordHome  # noqa: E402


def _settings(homes: tuple[DiscordHome, ...], token: str = "test-token"):
    home_ids = frozenset(h.channel_id for h in homes if h.channel_id > 0)

    def home_for_guild(guild_id):
        if guild_id is None or int(guild_id) <= 0:
            return None
        gid = int(guild_id)
        for home in homes:
            if home.guild_id == gid and home.channel_id > 0:
                return home
        return None

    def is_maestro_channel(channel_id: int) -> bool:
        if not home_ids:
            return True
        return channel_id in home_ids

    return SimpleNamespace(
        token=token,
        homes=homes,
        home_for_guild=home_for_guild,
        is_maestro_channel=is_maestro_channel,
    )


def _cfg(tmp: Path, **kwargs) -> BastionConfig:
    base = dict(
        repo_root=ROOT,
        state_dir=tmp,
        listen_host="127.0.0.1",
        listen_port=2222,
        poc_user="mbastion",
        pc_user="luipy",
        notify_guild_id=DEFAULT_NOTIFY_GUILD_ID,
        notify_channel_id=DEFAULT_NOTIFY_CHANNEL_ID,
        ready_timeout_s=2.0,
        ready_retry_s=0.1,
        connect_message="Device has just connected to the bastion.",
        discord_token="test-token",
    )
    base.update(kwargs)
    cfg = BastionConfig(**base)
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    return cfg


class BastionNotifyTests(unittest.TestCase):
    def test_authorized_team_maza_home(self) -> None:
        homes = (
            DiscordHome(
                guild_id=DEFAULT_NOTIFY_GUILD_ID,
                channel_id=DEFAULT_NOTIFY_CHANNEL_ID,
            ),
        )
        settings = _settings(homes)
        cfg = _cfg(Path(tempfile.mkdtemp()))
        channel_id, reason = resolve_authorized_channel(cfg, settings)  # type: ignore[arg-type]
        self.assertEqual(channel_id, DEFAULT_NOTIFY_CHANNEL_ID)
        self.assertEqual(reason, "ok")

    def test_unknown_guild_skipped_without_allowlist_change(self) -> None:
        homes = (DiscordHome(guild_id=111, channel_id=222),)
        settings = _settings(homes)
        cfg = _cfg(Path(tempfile.mkdtemp()))
        channel_id, reason = resolve_authorized_channel(cfg, settings)  # type: ignore[arg-type]
        self.assertIsNone(channel_id)
        self.assertIn("not a configured Maestro home", reason)

    def test_channel_mismatch_skipped(self) -> None:
        homes = (
            DiscordHome(
                guild_id=DEFAULT_NOTIFY_GUILD_ID,
                channel_id=999999999999999999,
            ),
        )
        settings = _settings(homes)
        cfg = _cfg(Path(tempfile.mkdtemp()))
        channel_id, reason = resolve_authorized_channel(cfg, settings)  # type: ignore[arg-type]
        self.assertIsNone(channel_id)
        self.assertIn("does not match home", reason)

    def test_post_skipped_when_unauthorized(self) -> None:
        homes = (DiscordHome(guild_id=1, channel_id=2),)
        settings = _settings(homes)
        cfg = _cfg(Path(tempfile.mkdtemp()))
        result = post_connect_notice(cfg, settings=settings)  # type: ignore[arg-type]
        self.assertTrue(result.skipped)
        self.assertFalse(result.ok)


class BastionLockTests(unittest.TestCase):
    def test_second_acquire_fails(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "session.lock"
        a = SessionLock(path)
        b = SessionLock(path)
        self.assertTrue(a.acquire())
        self.assertFalse(b.acquire())
        a.release()
        self.assertTrue(b.acquire())
        b.release()


class BastionConfigMessageTests(unittest.TestCase):
    def test_fixed_connect_message(self) -> None:
        cfg = _cfg(Path(tempfile.mkdtemp()))
        self.assertEqual(
            cfg.connect_message, "Device has just connected to the bastion."
        )


if __name__ == "__main__":
    unittest.main()
