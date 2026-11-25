"""Bastion PoC configuration (defaults + config.json + env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from maestro.settings import Settings, load_settings

# Team Maza Maestro home (guild / channel). Must match an entry in settings.homes.
DEFAULT_NOTIFY_GUILD_ID = 788074756044750891
DEFAULT_NOTIFY_CHANNEL_ID = 1543636451890176040

DEFAULT_LISTEN_HOST = "127.0.0.1"
DEFAULT_LISTEN_PORT = 2222
DEFAULT_POC_USER = "mbastion"
DEFAULT_PC_USER = "luipy"
DEFAULT_READY_TIMEOUT_S = 30.0
DEFAULT_READY_RETRY_S = 0.5
CONNECT_MESSAGE = "Device has just connected to the bastion."


@dataclass(frozen=True)
class BastionConfig:
    """Runtime paths and targets for the bastion PoC."""

    repo_root: Path
    state_dir: Path
    listen_host: str
    listen_port: int
    poc_user: str
    pc_user: str
    notify_guild_id: int
    notify_channel_id: int
    ready_timeout_s: float
    ready_retry_s: float
    connect_message: str
    discord_token: str

    @property
    def data_dir(self) -> Path:
        return self.state_dir / "bastion"

    @property
    def lock_path(self) -> Path:
        return self.data_dir / "session.lock"

    @property
    def identity_path(self) -> Path:
        """Private key Maestro uses to SSH to the PC through the tunnel."""
        return self.data_dir / "maestro_to_pc_ed25519"

    @property
    def identity_pub_path(self) -> Path:
        return Path(str(self.identity_path) + ".pub")

    @property
    def known_hosts_path(self) -> Path:
        return self.data_dir / "known_hosts"

    @property
    def listen_endpoint(self) -> str:
        return f"{self.listen_host}:{self.listen_port}"


def _bastion_raw(settings: Settings) -> dict:
    raw_path = settings.repo_root / "config.json"
    if not raw_path.is_file():
        return {}
    try:
        import json

        data = json.loads(raw_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    section = data.get("bastion")
    return section if isinstance(section, dict) else {}


def load_bastion_config(settings: Settings | None = None) -> BastionConfig:
    """Load bastion PoC config. Env overrides config.json overrides defaults."""
    settings = settings or load_settings()
    raw = _bastion_raw(settings)

    listen_host = (
        (os.environ.get("MAESTRO_BASTION_LISTEN_HOST") or "").strip()
        or str(raw.get("listen_host") or "").strip()
        or DEFAULT_LISTEN_HOST
    )
    try:
        listen_port = int(
            os.environ.get("MAESTRO_BASTION_LISTEN_PORT")
            or raw.get("listen_port")
            or DEFAULT_LISTEN_PORT
        )
    except (TypeError, ValueError):
        listen_port = DEFAULT_LISTEN_PORT

    poc_user = (
        (os.environ.get("MAESTRO_BASTION_POC_USER") or "").strip()
        or str(raw.get("poc_user") or "").strip()
        or DEFAULT_POC_USER
    )
    pc_user = (
        (os.environ.get("MAESTRO_BASTION_PC_USER") or "").strip()
        or str(raw.get("pc_user") or "").strip()
        or DEFAULT_PC_USER
    )
    try:
        notify_guild_id = int(
            os.environ.get("MAESTRO_BASTION_NOTIFY_GUILD_ID")
            or raw.get("notify_guild_id")
            or DEFAULT_NOTIFY_GUILD_ID
        )
    except (TypeError, ValueError):
        notify_guild_id = DEFAULT_NOTIFY_GUILD_ID
    try:
        notify_channel_id = int(
            os.environ.get("MAESTRO_BASTION_NOTIFY_CHANNEL_ID")
            or raw.get("notify_channel_id")
            or DEFAULT_NOTIFY_CHANNEL_ID
        )
    except (TypeError, ValueError):
        notify_channel_id = DEFAULT_NOTIFY_CHANNEL_ID
    try:
        ready_timeout_s = float(
            os.environ.get("MAESTRO_BASTION_READY_TIMEOUT_S")
            or raw.get("ready_timeout_seconds")
            or DEFAULT_READY_TIMEOUT_S
        )
    except (TypeError, ValueError):
        ready_timeout_s = DEFAULT_READY_TIMEOUT_S
    try:
        ready_retry_s = float(
            os.environ.get("MAESTRO_BASTION_READY_RETRY_S")
            or raw.get("ready_retry_interval_seconds")
            or DEFAULT_READY_RETRY_S
        )
    except (TypeError, ValueError):
        ready_retry_s = DEFAULT_READY_RETRY_S

    cfg = BastionConfig(
        repo_root=settings.repo_root,
        state_dir=settings.state_dir,
        listen_host=listen_host,
        listen_port=listen_port,
        poc_user=poc_user,
        pc_user=pc_user,
        notify_guild_id=notify_guild_id,
        notify_channel_id=notify_channel_id,
        ready_timeout_s=max(1.0, ready_timeout_s),
        ready_retry_s=max(0.1, ready_retry_s),
        connect_message=CONNECT_MESSAGE,
        discord_token=(settings.token or "").strip(),
    )
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    return cfg


def ensure_identity(cfg: BastionConfig) -> Path:
    """Create Maestro→PC ed25519 keypair if missing. Returns private key path."""
    priv = cfg.identity_path
    if priv.is_file():
        return priv
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    import subprocess

    subprocess.run(
        [
            "ssh-keygen",
            "-t",
            "ed25519",
            "-N",
            "",
            "-f",
            str(priv),
            "-C",
            "maestro-bastion-poc@lu-zero",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    os.chmod(priv, 0o600)
    if cfg.identity_pub_path.is_file():
        os.chmod(cfg.identity_pub_path, 0o644)
    return priv
