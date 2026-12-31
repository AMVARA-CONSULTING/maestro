from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from maestro.cursor_models import resolve_cursor_model


def _env_truthy(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    return raw.strip().casefold() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class DiscordHome:
    """One Maestro Discord home (guild + primary channel)."""

    guild_id: int
    channel_id: int


# Primary operator (Luipy). Always kept on the allowlist; sole restart authority.
LUIPY_DISCORD_ID = 488728568457854976


# Default persist-thread parent when config/env omit thread_home_channel_id.
_DEFAULT_THREAD_HOME_CHANNEL_ID = 1545493623259398284


@dataclass(frozen=True)
class Settings:
    token: str
    application_id: int
    public_key: str
    guild_id: int
    channel_id: int
    homes: tuple[DiscordHome, ...]
    thread_home_channel_id: int
    allowed_user_ids: frozenset[int]
    timezone: str
    cursor_agent_bin: str
    agent_local_bin: str
    cursor_usage_bin: Path
    cursor_agent_timeout: float
    cursor_agent_soft_timeout: float
    cursor_agent_soft_max_nudges: int
    cursor_agent_persist_timeout: float
    cursor_agent_default_model: str
    workspace: Path
    state_dir: Path
    prompts_dir: Path
    repo_root: Path
    catalog_dir: Path
    local_host: str
    nl_commands: bool
    message_content_intent: bool
    nl_router_timeout: float
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_api_key: str = "ollama"
    ollama_tunnel_script: Path = Path("/root/scripts/ollama-tunnel.sh")
    redmine_url: str = ""
    redmine_api_key: str = ""
    redmine_default_issue_id: int | None = None
    #: Idle days before persist threads auto-/thread_end. 0 disables.
    thread_idle_ttl_days: int = 7
    #: Laya (amvara8 ollaya) decide gates.
    laya_enabled: bool = True
    laya_ssh_host: str = "amvara8"
    #: Optional direct URL (e.g. tunnel). Empty → SSH + curl on laya_ssh_host.
    laya_url: str = ""
    laya_model: str = "laya:multilingual"
    #: Fine-tuned harm checkpoint (PyTorch sidecar on amvara8 :11436).
    laya_harm_model: str = "laya:harm-intent-multilingual"
    laya_harm_decide_port: int = 11436
    #: Fine-tuned catalog_project checkpoint (PyTorch sidecar :11437).
    laya_catalog_model: str = "laya:catalog-project-multilingual"
    laya_catalog_decide_port: int = 11437
    #: Min confidence to bind a catalog id.
    laya_catalog_min_confidence: float = 0.45
    #: Fine-tuned reply_quality checkpoint (PyTorch sidecar :11438).
    laya_reply_model: str = "laya:reply-quality-multilingual"
    laya_reply_decide_port: int = 11438
    laya_timeout_s: float = 3.5
    laya_min_confidence: float = 0.30
    #: Trust Laya ca vs ca_persist only at this bar (fail-open below).
    laya_session_mode_min_confidence: float = 0.70
    #: High bar if harm_block is on (model has many false positives).
    laya_harm_min_confidence: float = 0.85
    #: When False (default), never block on harm_intent — allowlisted ops only.
    #: Keep off until the harm fine-tune is trusted in production.
    laya_harm_block: bool = False
    laya_reply_min_confidence: float = 0.25
    #: Rewrite only when Laya is quite sure (prefer send / fail-open).
    laya_rewrite_min_confidence: float = 0.70
    laya_reply_max_rewrites: int = 3
    #: Phase 4 debate peer (#8303): ephemeral Cursor model id (not Discord picker).
    debate_cursor_model: str = "gpt-5.6-sol"
    debate_max_rounds: int = 3
    debate_timeout_s: float = 600.0
    #: Durable schedules ticker (#8524).
    schedules_enabled: bool = True
    schedules_tick_seconds: float = 60.0
    schedules_min_interval_seconds: int = 60
    schedules_stale_running_seconds: float = 7200.0
    #: VEMA Request Gateway (loopback HTTP). Off unless enabled + token set.
    vema_http_enabled: bool = False
    vema_http_host: str = "127.0.0.1"
    vema_http_port: int = 8765
    vema_http_token: str = ""
    vema_http_owner_id: int = LUIPY_DISCORD_ID
    #: Smart Session Resolver (NL ca_persist). mode: off|shadow|active
    smart_session_metadata_enabled: bool = True
    smart_session_request_summary: bool = True
    smart_session_mode: str = "off"
    smart_session_max_candidates: int = 5
    smart_session_expand_candidates: int = 10
    smart_session_gemma_model: str = "gemma4:latest"
    smart_session_gemma_timeout_s: float = 20.0
    smart_session_cursor_fallback_enabled: bool = True
    smart_session_cursor_fallback_timeout_s: float = 90.0
    #: Discord clarify buttons: idle timeout then auto New session (seconds).
    smart_session_clarify_timeout_s: float = 180.0

    @property
    def allowed_user_id(self) -> int:
        """Primary operator (Luipy). Kept for callers that expect a single id."""
        return LUIPY_DISCORD_ID

    @property
    def guild_ids(self) -> tuple[int, ...]:
        seen: list[int] = []
        for home in self.homes:
            if home.guild_id > 0 and home.guild_id not in seen:
                seen.append(home.guild_id)
        return tuple(seen)

    @property
    def channel_ids(self) -> frozenset[int]:
        return frozenset(h.channel_id for h in self.homes if h.channel_id > 0)

    def is_listen_guild(self, guild_id: int | None) -> bool:
        """True if NL / ca_persist may run in this guild.

        Empty guild set = no guild gate. DMs (guild_id None/0) are never allowed.
        Channel id is not checked: listen is guild-wide for allowlisted users.
        """
        if guild_id is None or int(guild_id) <= 0:
            return False
        allowed = self.guild_ids
        if not allowed:
            return True
        return int(guild_id) in allowed

    def is_maestro_channel(self, channel_id: int) -> bool:
        """True if channel is a configured home channel (legacy helper).

        Prefer is_listen_guild for NL / ca_persist gates and
        thread_home_channel_id_for(guild_id) for persist thread parents.
        Empty channel set = no channel gate (legacy channel_id=0).
        """
        allowed = self.channel_ids
        if not allowed:
            return True
        return channel_id in allowed

    def home_for_guild(self, guild_id: int | None) -> DiscordHome | None:
        """First configured home for this guild, or None."""
        if guild_id is None or int(guild_id) <= 0:
            return None
        gid = int(guild_id)
        for home in self.homes:
            if home.guild_id == gid and home.channel_id > 0:
                return home
        return None

    def guild_id_for_home_channel(self, channel_id: int | None) -> int | None:
        """Guild id whose configured home channel matches ``channel_id``."""
        if channel_id is None or int(channel_id) <= 0:
            return None
        cid = int(channel_id)
        for home in self.homes:
            if home.channel_id == cid and home.guild_id > 0:
                return int(home.guild_id)
        return None

    def thread_home_channel_id_for(self, guild_id: int | None) -> int:
        """Persist-thread parent channel for the source guild.

        Prefer that guild's home channel from homes[]. Fall back to the
        legacy global thread_home_channel_id only when the guild has no home.
        """
        home = self.home_for_guild(guild_id)
        if home is not None:
            return home.channel_id
        return int(self.thread_home_channel_id or 0)

    def is_allowed_user(self, user_id: int) -> bool:
        return int(user_id) in self.allowed_user_ids

    def is_owner(self, user_id: int) -> bool:
        """True for Luipy (restart + privileged ops)."""
        return int(user_id) == LUIPY_DISCORD_ID


def _load_thread_home_channel_id(
    discord_cfg: dict, homes: tuple[DiscordHome, ...]
) -> int:
    """Legacy fallback channel when a source guild has no homes[] entry.

    Persist threads normally open under the home channel of the guild where
    the operator spoke (see Settings.thread_home_channel_id_for).

    Priority for this fallback:
    1. DISCORD_THREAD_HOME_CHANNEL_ID env
    2. config discord.thread_home_channel_id
    3. Default preferred id if present in homes
    4. First home channel_id
    """
    env_raw = (os.environ.get("DISCORD_THREAD_HOME_CHANNEL_ID") or "").strip()
    if env_raw.isdigit():
        return int(env_raw)

    cfg_raw = discord_cfg.get("thread_home_channel_id")
    if cfg_raw is not None and str(cfg_raw).strip() != "":
        try:
            cid = int(cfg_raw)
        except (TypeError, ValueError):
            cid = 0
        if cid > 0:
            return cid

    home_ids = {h.channel_id for h in homes if h.channel_id > 0}
    if _DEFAULT_THREAD_HOME_CHANNEL_ID in home_ids:
        return _DEFAULT_THREAD_HOME_CHANNEL_ID
    if homes and homes[0].channel_id > 0:
        return homes[0].channel_id
    return _DEFAULT_THREAD_HOME_CHANNEL_ID


def _parse_home_pair(guild_raw: object, channel_raw: object) -> DiscordHome | None:
    try:
        guild_id = int(guild_raw or 0)
        channel_id = int(channel_raw or 0)
    except (TypeError, ValueError):
        return None
    if guild_id <= 0:
        return None
    return DiscordHome(guild_id=guild_id, channel_id=channel_id)


def _parse_homes_env(raw: str) -> list[DiscordHome]:
    """Parse DISCORD_HOMES=guild:channel,guild:channel."""
    out: list[DiscordHome] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            continue
        g_s, c_s = part.split(":", 1)
        home = _parse_home_pair(g_s.strip(), c_s.strip())
        if home is not None:
            out.append(home)
    return out


def _parse_homes_cfg(raw: object) -> list[DiscordHome]:
    if not isinstance(raw, list):
        return []
    out: list[DiscordHome] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        home = _parse_home_pair(item.get("guild_id"), item.get("channel_id"))
        if home is not None:
            out.append(home)
    return out


def _dedupe_homes(homes: list[DiscordHome]) -> tuple[DiscordHome, ...]:
    seen: set[tuple[int, int]] = set()
    out: list[DiscordHome] = []
    for home in homes:
        key = (home.guild_id, home.channel_id)
        if key in seen:
            continue
        seen.add(key)
        out.append(home)
    return tuple(out)


def _load_homes(discord_cfg: dict) -> tuple[DiscordHome, ...]:
    """Resolve Maestro Discord homes (dual-home capable).

    Priority:
    1. DISCORD_HOMES env (guild:channel,...)
    2. config discord.homes[]
    3. Legacy single DISCORD_GUILD_ID + DISCORD_CHANNEL_ID / config guild_id + channel_id
    """
    env_homes = (os.environ.get("DISCORD_HOMES") or "").strip()
    if env_homes:
        parsed = _parse_homes_env(env_homes)
        if parsed:
            return _dedupe_homes(parsed)

    cfg_homes = _parse_homes_cfg(discord_cfg.get("homes"))
    if cfg_homes:
        return _dedupe_homes(cfg_homes)

    legacy = _parse_home_pair(
        os.environ.get("DISCORD_GUILD_ID") or discord_cfg.get("guild_id") or 0,
        os.environ.get("DISCORD_CHANNEL_ID") or discord_cfg.get("channel_id") or 0,
    )
    if legacy is None:
        return ()
    return (legacy,)


def _parse_user_id(raw: object) -> int | None:
    try:
        uid = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if uid <= 0:
        return None
    return uid


def _load_allowed_user_ids(discord_cfg: dict) -> frozenset[int]:
    """Resolve Discord allowlist (multi-operator).

    Priority merge (all sources unioned; Luipy always included):
    1. MAESTRO_ALLOWED_USER_IDS env (comma-separated snowflakes)
    2. config discord.allowed_user_ids[]
    3. Legacy MAESTRO_ALLOWED_USER_ID / discord.allowed_user_id
    """
    ids: set[int] = {LUIPY_DISCORD_ID}

    env_multi = (os.environ.get("MAESTRO_ALLOWED_USER_IDS") or "").strip()
    if env_multi:
        for part in env_multi.split(","):
            uid = _parse_user_id(part.strip())
            if uid is not None:
                ids.add(uid)

    cfg_multi = discord_cfg.get("allowed_user_ids")
    if isinstance(cfg_multi, list):
        for item in cfg_multi:
            uid = _parse_user_id(item)
            if uid is not None:
                ids.add(uid)

    env_one = (os.environ.get("MAESTRO_ALLOWED_USER_ID") or "").strip()
    if env_one:
        uid = _parse_user_id(env_one)
        if uid is not None:
            ids.add(uid)

    cfg_one = discord_cfg.get("allowed_user_id")
    if cfg_one is not None:
        uid = _parse_user_id(cfg_one)
        if uid is not None:
            ids.add(uid)

    return frozenset(ids)


def load_settings(repo_root: Path | None = None) -> Settings:
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    load_dotenv(root / ".env")

    cfg_path = Path(os.environ.get("MAESTRO_CONFIG", str(root / "config.json")))
    raw: dict = {}
    if cfg_path.is_file():
        loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded

    discord_cfg = raw.get("discord") or {}
    ca_cfg = raw.get("cursor_agent") or {}
    # Prefer ``ollama``; fall back to legacy ``pi`` block (tunnel / base_url / api_key only).
    ollama_cfg = raw.get("ollama") or {}
    if not isinstance(ollama_cfg, dict):
        ollama_cfg = {}
    pi_cfg = raw.get("pi") or {}
    if not isinstance(pi_cfg, dict):
        pi_cfg = {}
    host_cfg = raw.get("host") or {}
    nl_cfg = raw.get("nl") or {}
    default_timeout = float(ca_cfg.get("timeout_seconds") or 3600)
    persist_raw = os.environ.get("MAESTRO_CURSOR_PERSIST_TIMEOUT")
    if persist_raw is None or str(persist_raw).strip() == "":
        persist_raw = ca_cfg.get("persist_timeout_seconds")
    if persist_raw is None or str(persist_raw).strip() == "":
        persist_timeout = 0.0
    else:
        persist_timeout = float(persist_raw)
    # 0 = no persist wall-clock cap. Checkpoints still apply.
    if persist_timeout < 0:
        persist_timeout = 0.0
    # Optional positive cap must still last at least as long as oneshot.
    if persist_timeout > 0 and persist_timeout < default_timeout:
        persist_timeout = default_timeout
    soft_timeout = float(
        os.environ.get("MAESTRO_CURSOR_SOFT_TIMEOUT")
        or ca_cfg.get("soft_timeout_seconds")
        or 1500
    )
    # Kept for config compat. Persist checkpoints auto-continue; this budget
    # no longer kills the turn.
    soft_max_nudges = int(
        os.environ.get("MAESTRO_CURSOR_SOFT_MAX_NUDGES")
        or ca_cfg.get("soft_max_nudges")
        or 0
    )
    if soft_max_nudges < 0:
        soft_max_nudges = 0
    if soft_timeout < 0:
        soft_timeout = 0.0
    # Soft wall only makes sense strictly below an optional persist hard wall.
    if (
        persist_timeout > 0
        and soft_timeout > 0
        and soft_timeout >= persist_timeout
    ):
        soft_timeout = 0.0

    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise RuntimeError("DISCORD_TOKEN is required in .env")

    allowed_user_ids = _load_allowed_user_ids(
        discord_cfg if isinstance(discord_cfg, dict) else {}
    )

    ws_raw = str(ca_cfg.get("workspace") or "/root")
    workspace = Path(ws_raw).expanduser().resolve()

    state_dir = Path(
        os.environ.get("MAESTRO_STATE_DIR", str(root / "data"))
    ).expanduser().resolve()
    state_dir.mkdir(parents=True, exist_ok=True)

    env_nl = _env_truthy("MAESTRO_NL_COMMANDS")
    nl_commands = (
        env_nl
        if env_nl is not None
        else bool(discord_cfg.get("nl_commands", nl_cfg.get("enabled", True)))
    )

    env_mci = _env_truthy("DISCORD_MESSAGE_CONTENT_INTENT")
    message_content_intent = (
        env_mci
        if env_mci is not None
        else bool(discord_cfg.get("message_content_intent", True))
    )

    nl_router_timeout = float(
        os.environ.get("MAESTRO_NL_ROUTER_TIMEOUT")
        or nl_cfg.get("router_timeout_seconds")
        or 180
    )

    from maestro.redmine_notes import MAESTRO_LOST_FOUND_ISSUE_ID

    redmine_url = (os.environ.get("REDMINE_URL") or "").strip().rstrip("/")
    redmine_api_key = (os.environ.get("REDMINE_API_KEY") or "").strip()
    raw_rm_default = (os.environ.get("REDMINE_DEFAULT_ISSUE_ID") or "").strip()
    redmine_default_issue_id: int | None = (
        int(raw_rm_default) if raw_rm_default.isdigit() else MAESTRO_LOST_FOUND_ISSUE_ID
    )

    # Operator default: 7 days idle → daily auto /doc_and_thread_end sweep. 0 disables.
    env_ttl = (os.environ.get("MAESTRO_THREAD_IDLE_TTL_DAYS") or "").strip()
    cfg_ttl = (
        discord_cfg.get("thread_idle_ttl_days")
        if isinstance(discord_cfg, dict)
        else None
    )
    raw_ttl = env_ttl if env_ttl else cfg_ttl
    thread_idle_ttl_days = 7
    if raw_ttl is not None and str(raw_ttl).strip() != "":
        try:
            thread_idle_ttl_days = int(raw_ttl)
        except (TypeError, ValueError):
            thread_idle_ttl_days = 7
    if thread_idle_ttl_days < 0:
        thread_idle_ttl_days = 0

    env_laya = _env_truthy("MAESTRO_LAYA_ENABLED")
    laya_enabled = True if env_laya is None else bool(env_laya)
    laya_ssh_host = (
        os.environ.get("MAESTRO_LAYA_SSH_HOST") or "amvara8"
    ).strip() or "amvara8"
    laya_url = (os.environ.get("MAESTRO_LAYA_URL") or "").strip().rstrip("/")
    laya_model = (
        os.environ.get("MAESTRO_LAYA_MODEL") or "laya:multilingual"
    ).strip() or "laya:multilingual"
    laya_harm_model = (
        os.environ.get("MAESTRO_LAYA_HARM_MODEL")
        or "laya:harm-intent-multilingual"
    ).strip() or "laya:harm-intent-multilingual"
    try:
        laya_harm_decide_port = int(
            os.environ.get("MAESTRO_LAYA_HARM_DECIDE_PORT") or 11436
        )
    except (TypeError, ValueError):
        laya_harm_decide_port = 11436
    if laya_harm_decide_port < 1 or laya_harm_decide_port > 65535:
        laya_harm_decide_port = 11436
    laya_catalog_model = (
        os.environ.get("MAESTRO_LAYA_CATALOG_MODEL")
        or "laya:catalog-project-multilingual"
    ).strip() or "laya:catalog-project-multilingual"
    try:
        laya_catalog_decide_port = int(
            os.environ.get("MAESTRO_LAYA_CATALOG_DECIDE_PORT") or 11437
        )
    except (TypeError, ValueError):
        laya_catalog_decide_port = 11437
    if laya_catalog_decide_port < 1 or laya_catalog_decide_port > 65535:
        laya_catalog_decide_port = 11437
    try:
        laya_catalog_min_confidence = float(
            os.environ.get("MAESTRO_LAYA_CATALOG_MIN_CONFIDENCE") or 0.45
        )
    except (TypeError, ValueError):
        laya_catalog_min_confidence = 0.45
    laya_reply_model = (
        os.environ.get("MAESTRO_LAYA_REPLY_MODEL")
        or "laya:reply-quality-multilingual"
    ).strip() or "laya:reply-quality-multilingual"
    try:
        laya_reply_decide_port = int(
            os.environ.get("MAESTRO_LAYA_REPLY_DECIDE_PORT") or 11438
        )
    except (TypeError, ValueError):
        laya_reply_decide_port = 11438
    if laya_reply_decide_port < 1 or laya_reply_decide_port > 65535:
        laya_reply_decide_port = 11438
    laya_timeout_s = float(os.environ.get("MAESTRO_LAYA_TIMEOUT_S") or 3.5)
    if laya_timeout_s < 1.0:
        laya_timeout_s = 1.0
    # 0.30: generic Laya decide floor (not used for session_mode).
    laya_min_confidence = float(os.environ.get("MAESTRO_LAYA_MIN_CONFIDENCE") or 0.30)
    # 0.70: follow Laya ca / ca_persist only when the model is sure.
    try:
        laya_session_mode_min_confidence = float(
            os.environ.get("MAESTRO_LAYA_SESSION_MODE_MIN_CONFIDENCE") or 0.70
        )
    except (TypeError, ValueError):
        laya_session_mode_min_confidence = 0.70
    # 0.85: only used when MAESTRO_LAYA_HARM_BLOCK is on.
    laya_harm_min_confidence = float(
        os.environ.get("MAESTRO_LAYA_HARM_MIN_CONFIDENCE") or 0.85
    )
    # Default off: model FPs (e.g. "revisa el flujo…" → harmful 0.95).
    env_harm_block = _env_truthy("MAESTRO_LAYA_HARM_BLOCK")
    laya_harm_block = False if env_harm_block is None else bool(env_harm_block)
    laya_reply_min_confidence = float(
        os.environ.get("MAESTRO_LAYA_REPLY_MIN_CONFIDENCE") or 0.25
    )
    laya_rewrite_min_confidence = float(
        os.environ.get("MAESTRO_LAYA_REWRITE_MIN_CONFIDENCE") or 0.70
    )
    laya_reply_max_rewrites = int(
        os.environ.get("MAESTRO_LAYA_REPLY_MAX_REWRITES") or 3
    )
    if laya_reply_max_rewrites < 0:
        laya_reply_max_rewrites = 0
    if laya_reply_max_rewrites > 5:
        laya_reply_max_rewrites = 5

    debate_cursor_model = (
        os.environ.get("MAESTRO_DEBATE_CURSOR_MODEL") or "gpt-5.6-sol"
    ).strip() or "gpt-5.6-sol"
    try:
        debate_max_rounds = int(os.environ.get("MAESTRO_DEBATE_MAX_ROUNDS") or 3)
    except (TypeError, ValueError):
        debate_max_rounds = 3
    if debate_max_rounds < 1:
        debate_max_rounds = 1
    if debate_max_rounds > 5:
        debate_max_rounds = 5
    try:
        debate_timeout_s = float(os.environ.get("MAESTRO_DEBATE_TIMEOUT_S") or 600)
    except (TypeError, ValueError):
        debate_timeout_s = 600.0
    if debate_timeout_s < 60.0:
        debate_timeout_s = 60.0
    schedules_cfg = raw.get("schedules") if isinstance(raw.get("schedules"), dict) else {}
    schedules_enabled = str(
        os.environ.get("MAESTRO_SCHEDULES_ENABLED")
        or schedules_cfg.get("enabled")
        or "1"
    ).strip().casefold() not in {"0", "false", "no", "off"}
    try:
        schedules_tick_seconds = float(
            os.environ.get("MAESTRO_SCHEDULES_TICK_S")
            or schedules_cfg.get("tick_seconds")
            or 60
        )
    except (TypeError, ValueError):
        schedules_tick_seconds = 60.0
    if schedules_tick_seconds < 15.0:
        schedules_tick_seconds = 15.0
    try:
        schedules_min_interval_seconds = int(
            os.environ.get("MAESTRO_SCHEDULES_MIN_INTERVAL_S")
            or schedules_cfg.get("min_interval_seconds")
            or 60
        )
    except (TypeError, ValueError):
        schedules_min_interval_seconds = 60
    if schedules_min_interval_seconds < 30:
        schedules_min_interval_seconds = 30
    try:
        schedules_stale_running_seconds = float(
            os.environ.get("MAESTRO_SCHEDULES_STALE_RUNNING_S")
            or schedules_cfg.get("stale_running_seconds")
            or 7200
        )
    except (TypeError, ValueError):
        schedules_stale_running_seconds = 7200.0
    if schedules_stale_running_seconds < 300.0:
        schedules_stale_running_seconds = 300.0

    vema_cfg = raw.get("vema") if isinstance(raw.get("vema"), dict) else {}
    env_vema = _env_truthy("VEMA_HTTP_ENABLED")
    vema_http_token = (os.environ.get("VEMA_HTTP_TOKEN") or "").strip()
    vema_http_enabled = (
        bool(env_vema)
        if env_vema is not None
        else bool(vema_cfg.get("enabled", False))
    )
    # Token required to actually listen; enabled alone is not enough.
    if not vema_http_token:
        vema_http_enabled = False
    vema_http_host = (
        os.environ.get("VEMA_HTTP_HOST")
        or str(vema_cfg.get("host") or "127.0.0.1")
    ).strip() or "127.0.0.1"
    try:
        vema_http_port = int(
            os.environ.get("VEMA_HTTP_PORT") or vema_cfg.get("port") or 8765
        )
    except (TypeError, ValueError):
        vema_http_port = 8765
    if vema_http_port < 1 or vema_http_port > 65535:
        vema_http_port = 8765
    try:
        vema_http_owner_id = int(
            os.environ.get("VEMA_HTTP_OWNER_ID")
            or vema_cfg.get("owner_id")
            or LUIPY_DISCORD_ID
        )
    except (TypeError, ValueError):
        vema_http_owner_id = LUIPY_DISCORD_ID
    if vema_http_owner_id <= 0:
        vema_http_owner_id = LUIPY_DISCORD_ID

    ss_cfg = raw.get("smart_session") if isinstance(raw.get("smart_session"), dict) else {}
    smart_session_metadata_enabled = bool(ss_cfg.get("metadata_enabled", True))
    smart_session_request_summary = bool(ss_cfg.get("request_summary_on_first_turn", True))
    smart_session_mode = str(ss_cfg.get("mode") or "off").strip().casefold()
    if smart_session_mode not in {"off", "shadow", "active"}:
        smart_session_mode = "off"
    try:
        smart_session_max_candidates = int(ss_cfg.get("max_candidates") or 5)
    except (TypeError, ValueError):
        smart_session_max_candidates = 5
    try:
        smart_session_expand_candidates = int(ss_cfg.get("expand_candidates") or 10)
    except (TypeError, ValueError):
        smart_session_expand_candidates = 10
    smart_session_max_candidates = max(1, min(20, smart_session_max_candidates))
    smart_session_expand_candidates = max(1, min(40, smart_session_expand_candidates))
    smart_session_gemma_model = (
        str(ss_cfg.get("gemma_model") or "gemma4:latest").strip() or "gemma4:latest"
    )
    try:
        smart_session_gemma_timeout_s = float(ss_cfg.get("gemma_timeout_s") or 20.0)
    except (TypeError, ValueError):
        smart_session_gemma_timeout_s = 20.0
    smart_session_gemma_timeout_s = max(5.0, min(120.0, smart_session_gemma_timeout_s))
    smart_session_cursor_fallback_enabled = bool(
        ss_cfg.get("cursor_fallback_enabled", True)
    )
    try:
        smart_session_cursor_fallback_timeout_s = float(
            ss_cfg.get("cursor_fallback_timeout_s") or 90.0
        )
    except (TypeError, ValueError):
        smart_session_cursor_fallback_timeout_s = 90.0
    smart_session_cursor_fallback_timeout_s = max(
        15.0, min(300.0, smart_session_cursor_fallback_timeout_s)
    )
    try:
        smart_session_clarify_timeout_s = float(
            ss_cfg.get("clarify_timeout_s") or 180.0
        )
    except (TypeError, ValueError):
        smart_session_clarify_timeout_s = 180.0
    smart_session_clarify_timeout_s = max(
        60.0, min(900.0, smart_session_clarify_timeout_s)
    )
    env_ss_mode = (os.environ.get("MAESTRO_SMART_SESSION_MODE") or "").strip().casefold()
    if env_ss_mode in {"off", "shadow", "active"}:
        smart_session_mode = env_ss_mode

    homes = _load_homes(discord_cfg if isinstance(discord_cfg, dict) else {})
    primary = homes[0] if homes else DiscordHome(guild_id=0, channel_id=0)
    discord_cfg_dict = discord_cfg if isinstance(discord_cfg, dict) else {}
    thread_home_channel_id = _load_thread_home_channel_id(discord_cfg_dict, homes)

    tunnel_raw = str(
        os.environ.get("MAESTRO_OLLAMA_TUNNEL_SCRIPT")
        or ollama_cfg.get("tunnel_script")
        or pi_cfg.get("tunnel_script")
        or "/root/scripts/ollama-tunnel.sh"
    )

    return Settings(
        token=token,
        application_id=int(
            os.environ.get("DISCORD_APPLICATION_ID")
            or discord_cfg.get("application_id")
            or 0
        ),
        public_key=(os.environ.get("DISCORD_PUBLIC_KEY") or "").strip(),
        guild_id=primary.guild_id,
        channel_id=primary.channel_id,
        homes=homes,
        thread_home_channel_id=thread_home_channel_id,
        allowed_user_ids=allowed_user_ids,
        timezone=str(raw.get("timezone") or "UTC"),
        cursor_agent_bin=str(
            os.environ.get("CURSOR_AGENT_BIN")
            or ca_cfg.get("bin_path")
            or "/root/.local/bin/cursor-agent"
        ),
        agent_local_bin=str(
            os.environ.get("CURSOR_AGENT_LOCAL_BIN")
            or ca_cfg.get("agent_local_bin")
            or "/root/.local/bin/agent-local"
        ),
        cursor_usage_bin=Path(
            os.environ.get("CURSOR_USAGE_BIN")
            or ca_cfg.get("usage_bin")
            or (root / "scripts" / "cursor-usage")
        ).expanduser().resolve(),
        cursor_agent_timeout=default_timeout,
        cursor_agent_soft_timeout=soft_timeout,
        cursor_agent_soft_max_nudges=soft_max_nudges,
        cursor_agent_persist_timeout=persist_timeout,
        cursor_agent_default_model=resolve_cursor_model(
            str(
                os.environ.get("MAESTRO_CURSOR_MODEL")
                or ca_cfg.get("default_model")
                or "auto"
            ).strip()
            or "auto"
        ).model,
        workspace=workspace,
        state_dir=state_dir,
        prompts_dir=root / "prompts",
        repo_root=root,
        catalog_dir=root / "catalog",
        local_host=str(host_cfg.get("name") or "lu-zero").strip().casefold() or "lu-zero",
        nl_commands=nl_commands,
        message_content_intent=message_content_intent,
        nl_router_timeout=nl_router_timeout,
        ollama_base_url=str(
            os.environ.get("MAESTRO_OLLAMA_BASE_URL")
            or ollama_cfg.get("base_url")
            or pi_cfg.get("ollama_base_url")
            or "http://127.0.0.1:11434"
        ).strip()
        or "http://127.0.0.1:11434",
        ollama_api_key=str(
            os.environ.get("MAESTRO_OLLAMA_API_KEY")
            or ollama_cfg.get("api_key")
            or pi_cfg.get("api_key")
            or "ollama"
        ).strip()
        or "ollama",
        ollama_tunnel_script=Path(tunnel_raw).expanduser().resolve(),
        redmine_url=redmine_url,
        redmine_api_key=redmine_api_key,
        redmine_default_issue_id=redmine_default_issue_id,
        thread_idle_ttl_days=thread_idle_ttl_days,
        laya_enabled=laya_enabled,
        laya_ssh_host=laya_ssh_host,
        laya_url=laya_url,
        laya_model=laya_model,
        laya_harm_model=laya_harm_model,
        laya_harm_decide_port=laya_harm_decide_port,
        laya_catalog_model=laya_catalog_model,
        laya_catalog_decide_port=laya_catalog_decide_port,
        laya_catalog_min_confidence=laya_catalog_min_confidence,
        laya_reply_model=laya_reply_model,
        laya_reply_decide_port=laya_reply_decide_port,
        laya_timeout_s=laya_timeout_s,
        laya_min_confidence=laya_min_confidence,
        laya_session_mode_min_confidence=laya_session_mode_min_confidence,
        laya_harm_min_confidence=laya_harm_min_confidence,
        laya_harm_block=laya_harm_block,
        laya_reply_min_confidence=laya_reply_min_confidence,
        laya_rewrite_min_confidence=laya_rewrite_min_confidence,
        laya_reply_max_rewrites=laya_reply_max_rewrites,
        debate_cursor_model=debate_cursor_model,
        debate_max_rounds=debate_max_rounds,
        debate_timeout_s=debate_timeout_s,
        schedules_enabled=schedules_enabled,
        schedules_tick_seconds=schedules_tick_seconds,
        schedules_min_interval_seconds=schedules_min_interval_seconds,
        schedules_stale_running_seconds=schedules_stale_running_seconds,
        vema_http_enabled=vema_http_enabled,
        vema_http_host=vema_http_host,
        vema_http_port=vema_http_port,
        vema_http_token=vema_http_token,
        vema_http_owner_id=vema_http_owner_id,
        smart_session_metadata_enabled=smart_session_metadata_enabled,
        smart_session_request_summary=smart_session_request_summary,
        smart_session_mode=smart_session_mode,
        smart_session_max_candidates=smart_session_max_candidates,
        smart_session_expand_candidates=smart_session_expand_candidates,
        smart_session_gemma_model=smart_session_gemma_model,
        smart_session_gemma_timeout_s=smart_session_gemma_timeout_s,
        smart_session_cursor_fallback_enabled=smart_session_cursor_fallback_enabled,
        smart_session_cursor_fallback_timeout_s=smart_session_cursor_fallback_timeout_s,
        smart_session_clarify_timeout_s=smart_session_clarify_timeout_s,
    )
