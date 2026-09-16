"""Run pi (pi.dev / earendil) with Ollama gemma4 for /pi and /pi_pers."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shlex
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from maestro.cursor_agent import AgentCancelled, AgentProcSlot, kill_agent_process
from maestro.ollama_tunnel import ensure_ollama_reachable
from maestro.sanitize import sanitize_for_discord

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str], Awaitable[None]]

# Lean tool surface for fleet ops (write/edit included when Luipy asks for changes).
_PI_TOOLS = "read,bash,grep,find,ls,write,edit"

_ACTION_REQUEST = re.compile(
    r"(?is)\b("
    r"screenshot|captura|adjunt|attach|chrome-screenshot|"
    r"write|edit|crea|create|guarda|save|saca|genera|"
    r"ejecuta|run|ssh |systemctl|docker "
    r")\b"
)
_SUCCESSISH_OR_INTENDED = re.compile(
    r"(?is)\b("
    r"utilitzar[eé]|utilizar[eé]|utilizaré|utilitzaré|"
    r"I will (?:run|use|execute)|voy a (?:usar|ejecutar|hacer)|"
    r"haré|hare |far[eé]|"
    r"complet|success|guardad|adjuntad|capturad|"
    r"chrome-screenshot\.sh"
    r")\b"
)
_CODE_FENCE_CMD = re.compile(
    r"(?is)```(?:bash|sh|shell)?\s*\n([^\n]*chrome-screenshot\.sh[^\n]*)\n```"
)

# Lightweight operator-language lock for gemma4 (avoids Catalan default bleed).
_CATALAN_MARKERS = re.compile(
    r"(?i)\b("
    r"si\s+us\s+plau|sisplau|aix[oò]|aquest[ae]?|aquesta|amb\s+el|"
    r"feu|fes-me|adjunta'm|captura'm|gr[aà]cies|siusplau|"
    r"podries|pots\s+fer|en\s+catal[aà]"
    r")\b"
)
_CASTILIAN_MARKERS = re.compile(
    r"(?i)\b("
    r"adj[uú]ntame|adjuntamelo|s[aá]came|saca\s+un|por\s+favor|"
    r"hazme|haz\s+una|necesito|quiero|examen|gracias|"
    r"en\s+castellano|en\s+espa[nñ]ol"
    r")\b"
)
_ENGLISH_MARKERS = re.compile(
    r"(?i)\b(please|screenshot|attach|thanks|hello|exam)\b"
)


def detect_operator_language_lock(text: str) -> str | None:
    """Return an explicit language lock line for the model, or None."""
    t = (text or "").strip()
    if not t:
        return None
    if _CATALAN_MARKERS.search(t):
        return (
            "Operator language lock: **Catalan**. Answer only in Catalan "
            "(not Castilian Spanish)."
        )
    if _CASTILIAN_MARKERS.search(t):
        return (
            "Operator language lock: **Castilian Spanish**. Answer only in "
            "Castilian Spanish (not Catalan)."
        )
    if _ENGLISH_MARKERS.search(t) and not re.search(r"[áéíóúñ¿¡]", t, re.I):
        return "Operator language lock: **English**. Answer only in English."
    return None


@dataclass(frozen=True)
class PiAgentResult:
    session_id: str
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float
    model: str
    tunnel_started: bool
    pi_session_id: str = ""
    tools_used: tuple[str, ...] = field(default_factory=tuple)
    hallucinated: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.hallucinated

    def discord_text(self, *, secret_literals: list[str] | None = None) -> str:
        body = (self.stdout or "").strip()
        if not body and self.stderr.strip():
            body = self.stderr.strip()
        if not body:
            body = f"pi finished with exit code {self.exit_code} and no output."
        if self.hallucinated:
            tools = ", ".join(self.tools_used) if self.tools_used else "(none)"
            body = (
                "**Execution rejected — response looked simulated (no real tool run).**\n"
                f"Tools used this run: `{tools}`.\n"
                "Showing a command in a code block is not the same as running `bash`. "
                "Re-run `/pi` and require a real tool call; do not trust the narrative below "
                "as completed work.\n\n"
                f"{body}"
            )
        if not self.ok:
            err = self.stderr.strip()
            if err and err not in body:
                body = f"{body}\n\n**stderr:**\n```\n{err[:1500]}\n```"
        return sanitize_for_discord(body, secret_literals=secret_literals)


def resolve_pi_bin(*, repo_root: Path, configured: str | None) -> str:
    if configured:
        p = Path(configured).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p.resolve())
        raise RuntimeError(f"pi bin is not executable: {p}")
    local = repo_root / "node_modules" / ".bin" / "pi"
    if local.is_file() and os.access(local, os.X_OK):
        return str(local.resolve())
    raise RuntimeError(
        "pi not found. Run `npm install --omit=dev` in the Maestro repo "
        "or set pi.bin_path in config.json."
    )


def _ollama_openai_base_url(base_url: str) -> str:
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        return root
    return f"{root}/v1"


def ensure_pi_config(
    *,
    config_dir: Path,
    ollama_base_url: str,
    provider: str,
    model: str,
    api_key: str,
) -> Path:
    """Write project-local models.json for Ollama (amvara8 via tunnel)."""
    config_dir.mkdir(parents=True, exist_ok=True)
    models_path = config_dir / "models.json"
    payload = {
        "providers": {
            provider: {
                "baseUrl": _ollama_openai_base_url(ollama_base_url),
                "api": "openai-completions",
                "apiKey": api_key,
                "compat": {
                    "supportsDeveloperRole": False,
                    "supportsReasoningEffort": False,
                },
                "models": [
                    {
                        "id": model,
                        "name": f"{model} (Ollama via tunnel)",
                        "reasoning": False,
                        "input": ["text", "image"],
                        "contextWindow": 128000,
                        "maxTokens": 8192,
                        "cost": {
                            "input": 0,
                            "output": 0,
                            "cacheRead": 0,
                            "cacheWrite": 0,
                        },
                    }
                ],
            }
        }
    }
    models_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return config_dir


def _message_text(content: object) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks: list[str] = []
        for part in content:
            if isinstance(part, str):
                chunks.append(part)
            elif isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str):
                    chunks.append(text)
        return "".join(chunks)
    return str(content)


def parse_pi_json_stdout(raw: str) -> tuple[str, tuple[str, ...]]:
    """Extract final assistant text and tool names from pi `--mode json` NDJSON."""
    tools: list[str] = []
    last_assistant = ""
    for line in raw.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        etype = event.get("type")
        if etype == "tool_execution_start":
            name = event.get("toolName") or event.get("tool_name")
            if isinstance(name, str) and name:
                tools.append(name)
        elif etype == "message_end":
            message = event.get("message") or {}
            if isinstance(message, dict) and message.get("role") == "assistant":
                text = _message_text(message.get("content")).strip()
                if text:
                    last_assistant = text
        elif etype == "agent_end":
            messages = event.get("messages") or []
            if isinstance(messages, list):
                for message in messages:
                    if not isinstance(message, dict):
                        continue
                    if message.get("role") != "assistant":
                        continue
                    text = _message_text(message.get("content")).strip()
                    if text:
                        last_assistant = text
    seen: set[str] = set()
    ordered: list[str] = []
    for name in tools:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return last_assistant, tuple(ordered)


def looks_like_hallucinated_tool_use(
    *,
    user_request: str,
    assistant_text: str,
    tools_used: tuple[str, ...],
) -> bool:
    """True when an actionable request got a fake/intended-tool narrative without tools."""
    text = (assistant_text or "").strip()
    if not text:
        return False
    actionable = bool(_ACTION_REQUEST.search(user_request or ""))
    if not actionable:
        return False
    if tools_used:
        return False
    if _CODE_FENCE_CMD.search(text):
        return True
    if _SUCCESSISH_OR_INTENDED.search(text):
        return True
    return False


def _pi_subprocess_env(*, config_dir: Path) -> dict[str, str]:
    merged = os.environ.copy()
    merged["PI_CODING_AGENT_DIR"] = str(config_dir.resolve())
    merged["PI_OFFLINE"] = "1"
    merged["MAESTRO_AGENT"] = "1"
    return merged


def _script_argv(inner: list[str]) -> list[str]:
    return ["script", "-q", "-c", " ".join(shlex.quote(part) for part in inner), "/dev/null"]


def build_pi_user_message(
    *,
    user_request: str,
    session_context: str | None = None,
) -> str:
    parts = [
        "### Execution reminder",
        "",
        "- Match the operator language exactly (Castilian ≠ Catalan).",
        "- If the task needs a screenshot/file/change: call real tools this turn. "
        "Do not only paste a command.",
        "",
    ]
    lock = detect_operator_language_lock(user_request)
    if lock:
        parts.extend([lock, ""])
    parts.extend(
        [
            "### Operator request",
            "",
            user_request.strip(),
        ]
    )
    if session_context and session_context.strip():
        parts.extend(["", "### Session context", "", session_context.strip()])
    return "\n".join(parts).strip()


def new_pi_session_id() -> str:
    """Stable id for Discord persist ↔ pi `--session-id`."""
    return uuid4().hex


async def call_pi_agent(
    *,
    repo_root: Path,
    state_dir: Path,
    workspace: Path,
    prompt_path: Path,
    user_request: str,
    session_context: str | None = None,
    bin_path: str | None = None,
    ollama_base_url: str,
    tunnel_script: Path,
    provider: str,
    model: str,
    api_key: str,
    timeout_seconds: float,
    pi_session_id: str | None = None,
    append_system_prompt: bool = True,
    proc_slot: AgentProcSlot | None = None,
    on_progress: ProgressCallback | None = None,
) -> PiAgentResult:
    if not user_request.strip():
        raise ValueError("user_request must not be empty")
    if not workspace.is_dir():
        raise RuntimeError(f"Workspace is not a directory: {workspace}")
    if append_system_prompt and not prompt_path.is_file():
        raise RuntimeError(f"Pi prompt not found: {prompt_path}")

    async def progress(msg: str) -> None:
        if on_progress is not None:
            await on_progress(msg)

    local_id = uuid4().hex[:12]
    started = datetime.now(timezone.utc)
    if proc_slot is not None:
        proc_slot.local_id = local_id
        if proc_slot.cancelled:
            raise AgentCancelled(
                f"pi cancelled before start (local {local_id})"
            )

    binary = resolve_pi_bin(repo_root=repo_root, configured=bin_path)
    config_dir = ensure_pi_config(
        config_dir=state_dir / "pi" / "agent",
        ollama_base_url=ollama_base_url,
        provider=provider,
        model=model,
        api_key=api_key,
    )
    session_dir = state_dir / "pi" / "sessions"
    session_dir.mkdir(parents=True, exist_ok=True)

    user_message = build_pi_user_message(
        user_request=user_request,
        session_context=session_context,
    )

    log_dir = state_dir / "pi" / "runs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    run_log = log_dir / f"{stamp}-{local_id}.log"
    user_prompt_file = log_dir / f"{stamp}-{local_id}-prompt.txt"
    user_prompt_file.write_text(user_message, encoding="utf-8")

    persist = bool(pi_session_id and pi_session_id.strip())
    session_label = pi_session_id.strip() if persist else ""

    run_log.write_text(
        "\n".join(
            [
                f"local_id={local_id}",
                f"pi_session_id={session_label}",
                f"started_utc={started.isoformat()}",
                f"workspace={workspace}",
                f"model={model}",
                f"provider={provider}",
                f"prompt={prompt_path}",
                f"binary={binary}",
                f"tools={_PI_TOOLS}",
                "",
                "=== user message ===",
                user_message,
                "",
            ]
        ),
        encoding="utf-8",
    )

    reachable, tunnel_started = await ensure_ollama_reachable(
        base_url=ollama_base_url,
        tunnel_script=tunnel_script,
        on_progress=on_progress,
    )
    if not reachable:
        raise ConnectionError(
            "Could not reach Ollama after several attempts. "
            "Check the SSH tunnel (`ollama-tunnel.sh`) and amvara8."
        )

    await progress(f"Running **pi** with `{model}`…")

    inner_cmd = [
        binary,
        "-p",
        "--mode",
        "json",
        "--provider",
        provider,
        "--model",
        model,
        "--api-key",
        api_key,
        "--tools",
        _PI_TOOLS,
        "--approve",
        "--offline",
        "--session-dir",
        str(session_dir),
    ]
    if persist:
        inner_cmd.extend(["--session-id", session_label])
    else:
        inner_cmd.append("--no-session")
    if append_system_prompt:
        inner_cmd.extend(["--append-system-prompt", str(prompt_path)])
    inner_cmd.append(f"@{user_prompt_file}")
    cmd = _script_argv(inner_cmd)

    logger.info(
        "pi local=%s persist=%s model=%s tools=%s",
        local_id,
        session_label or "-",
        model,
        _PI_TOOLS,
    )

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(workspace),
        env=_pi_subprocess_env(config_dir=config_dir),
        start_new_session=True,
    )
    if proc_slot is not None:
        proc_slot.proc = proc
        if proc_slot.cancelled:
            kill_agent_process(proc)
            raise AgentCancelled(
                f"pi cancelled at start (local {local_id})"
            )

    try:
        stdout_b, stderr_b = await asyncio.wait_for(
            proc.communicate(),
            timeout=float(timeout_seconds),
        )
    except asyncio.TimeoutError:
        kill_agent_process(proc)
        await proc.communicate()
        raise TimeoutError(
            f"pi timed out after {timeout_seconds}s (local {local_id})"
        ) from None
    finally:
        if proc_slot is not None and proc_slot.proc is proc:
            proc_slot.proc = None

    if proc_slot is not None and proc_slot.cancelled:
        raise AgentCancelled(f"pi cancelled (local {local_id})")

    duration = (datetime.now(timezone.utc) - started).total_seconds()
    raw_stdout = stdout_b.decode("utf-8", errors="replace")
    stderr = stderr_b.decode("utf-8", errors="replace")
    exit_code = proc.returncode if proc.returncode is not None else -1

    assistant_text, tools_used = parse_pi_json_stdout(raw_stdout)
    display_stdout = assistant_text.strip() if assistant_text.strip() else raw_stdout
    hallucinated = looks_like_hallucinated_tool_use(
        user_request=user_request,
        assistant_text=display_stdout,
        tools_used=tools_used,
    )
    if hallucinated and exit_code == 0:
        exit_code = 2

    with run_log.open("a", encoding="utf-8") as fp:
        fp.write(f"exit_code={exit_code}\n")
        fp.write(f"duration_seconds={duration:.1f}\n")
        fp.write(f"tunnel_started={tunnel_started}\n")
        fp.write(f"tools_used={','.join(tools_used) if tools_used else ''}\n")
        fp.write(f"hallucinated={hallucinated}\n\n")
        fp.write("=== stdout (raw json) ===\n")
        fp.write(raw_stdout)
        fp.write("\n\n=== assistant text ===\n")
        fp.write(display_stdout)
        fp.write("\n\n=== stderr ===\n")
        fp.write(stderr)
        fp.write("\n")

    logger.info(
        "pi local=%s exit=%s duration=%.1fs tools=%s hallucinated=%s",
        local_id,
        exit_code,
        duration,
        tools_used,
        hallucinated,
    )

    return PiAgentResult(
        session_id=local_id,
        exit_code=exit_code,
        stdout=display_stdout,
        stderr=stderr,
        duration_seconds=duration,
        model=model,
        tunnel_started=tunnel_started,
        pi_session_id=session_label,
        tools_used=tools_used,
        hallucinated=hallucinated,
    )
