"""Run cursor-agent sessions for /ca."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from maestro.sanitize import sanitize_for_discord

logger = logging.getLogger(__name__)

# Operator keyword in the Discord message (case-insensitive substring).
ASK_MODE_MARKER = "ASK MODE"

# Cursor chat store metadata values (CLI --mode ask → "search"; agent → "default").
CursorStoreMode = Literal["default", "search", "plan"]
CliExecutionMode = Literal["agent", "ask"]


class AgentCancelled(Exception):
    """Raised when the operator stops an in-flight cursor-agent run."""


class SoftWallTimeout(TimeoutError):
    """Agent killed after the soft wall; caller may inject a checkpoint resume.

    Soft wall must not clear the persist thread queue. An optional persist
    hard wall is a wall-clock cap (plain TimeoutError); that path keeps
    drop-queue behaviour. Default persist has no hard wall.
    """

    def __init__(self, message: str, *, timeout_seconds: float) -> None:
        super().__init__(message)
        self.timeout_seconds = float(timeout_seconds)


# Remaining persist time below this is treated as the hard wall already reached.
PERSIST_HARD_WALL_MIN_REMAINING = 1.0


def next_persist_slice_timeout(
    *,
    elapsed_seconds: float,
    soft_seconds: float,
    hard_seconds: float,
) -> tuple[float, bool] | None:
    """Return ``(timeout, soft_wall)`` for the next persist attempt.

    ``hard_seconds <= 0`` means no persist wall-clock cap. Soft checkpoints
    then repeat until the agent finishes or the operator stops the turn.

    With a positive cap, soft checkpoints apply only while remaining
    wall-clock time is strictly above the soft limit. The last slice uses
    remaining time as a hard timeout. ``None`` means the persist hard wall
    is already reached, or persist is unbounded with no soft checkpoint.
    """
    soft = float(soft_seconds)
    hard = float(hard_seconds)
    if hard <= 0:
        if soft > 0:
            return soft, True
        return None
    remaining = hard - max(0.0, float(elapsed_seconds))
    if remaining < PERSIST_HARD_WALL_MIN_REMAINING:
        return None
    if soft > 0 and remaining > soft:
        return soft, True
    return remaining, False


# Injected on soft wall for persist resumes (English, ASD-STE100-friendly).
SOFT_WALL_CHECKPOINT_PROMPT = """Soft wall: Maestro paused this turn at the configured checkpoint and will resume automatically.

Review what you already did and the current workspace state. Say clearly whether (1) the operator task was already finished, (2) you were still working productively, or (3) you were stuck, looping, or blocked.

If finished, report the result only.
If still working, continue from the last safe point. Do not stop because of this checkpoint. Do not repeat completed work.
If stuck or in error, stop and report the failure with the smallest useful next step for the operator.

Do not restart the whole task from scratch unless necessary."""


@dataclass
class AgentProcSlot:
    """Mutable handle so Discord can kill one thread's cursor-agent only."""

    proc: asyncio.subprocess.Process | None = None
    cancelled: bool = False
    local_id: str = field(default="")

    def request_cancel(self) -> bool:
        """Mark cancelled and SIGKILL the process group if live. True if a proc was hit."""
        self.cancelled = True
        proc = self.proc
        if proc is None:
            return False
        kill_agent_process(proc)
        return True


def kill_agent_process(proc: asyncio.subprocess.Process) -> None:
    """Best-effort kill of cursor-agent (process group when started in a new session)."""
    if proc.returncode is not None:
        return
    pid = proc.pid
    if pid is None:
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except PermissionError:
        try:
            proc.kill()
        except ProcessLookupError:
            return
    except OSError:
        try:
            proc.kill()
        except ProcessLookupError:
            return


@dataclass(frozen=True)
class CursorAgentResult:
    session_id: str
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    def discord_text(self, *, secret_literals: list[str] | None = None) -> str:
        body = (self.stdout or "").strip()
        if not body and self.stderr.strip():
            body = self.stderr.strip()
        if not body:
            body = f"cursor-agent finished with exit code {self.exit_code} and no output."
        if not self.ok:
            err = self.stderr.strip()
            if err and err not in body:
                body = f"{body}\n\n**stderr:**\n```\n{err[:1500]}\n```"
        return sanitize_for_discord(body, secret_literals=secret_literals)


def agent_subprocess_env() -> dict[str, str]:
    """Env for cursor-agent children: mark as agent so restart CLI refuses ``operator``."""
    env = os.environ.copy()
    env["MAESTRO_AGENT"] = "1"
    return env


def wants_ask_mode(text: str) -> bool:
    """True when the operator message contains the ``ASK MODE`` keyword."""
    return ASK_MODE_MARKER.casefold() in (text or "").casefold()


def resolve_cli_execution_mode(
    user_request: str,
    *,
    cli_mode: CliExecutionMode | None = None,
) -> CliExecutionMode:
    """Resolve ask vs agent for one cursor-agent invocation.

    Explicit ``cli_mode`` wins. Otherwise detect ``ASK MODE`` in ``user_request``.
    """
    if cli_mode in ("agent", "ask"):
        return cli_mode
    return "ask" if wants_ask_mode(user_request) else "agent"


def cursor_chats_root() -> Path:
    """Directory that holds per-chat ``store.db`` trees (``~/.cursor/chats``)."""
    override = os.environ.get("CURSOR_CHATS_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cursor" / "chats"


def find_cursor_chat_stores(chat_id: str) -> list[Path]:
    """Return ``store.db`` paths for a Cursor chat id (usually one)."""
    cid = (chat_id or "").strip()
    if not cid or "/" in cid or cid in (".", ".."):
        return []
    root = cursor_chats_root()
    if not root.is_dir():
        return []
    return sorted(root.glob(f"*/{cid}/store.db"))


def set_cursor_chat_store_mode(chat_id: str, mode: CursorStoreMode) -> int:
    """Force sticky CLI mode in chat ``store.db`` meta.

    cursor-agent persists ``--mode ask|plan`` on the chat. There is no
    ``--mode agent`` flag; agent is metadata ``mode=default``. Returns how many
    store files were updated (0 if chat/store missing yet).
    """
    if mode not in ("default", "search", "plan"):
        raise ValueError(f"unsupported store mode: {mode!r}")
    updated = 0
    for db_path in find_cursor_chat_stores(chat_id):
        try:
            con = sqlite3.connect(str(db_path))
            try:
                row = con.execute("SELECT key, value FROM meta LIMIT 1").fetchone()
                if not row:
                    continue
                key, value = row
                raw = bytes.fromhex(value) if isinstance(value, str) else bytes(value)
                meta = json.loads(raw.decode("utf-8"))
                if not isinstance(meta, dict):
                    continue
                if meta.get("mode") == mode:
                    updated += 1
                    continue
                meta["mode"] = mode
                new_raw = json.dumps(meta, separators=(",", ":")).encode("utf-8")
                con.execute(
                    "UPDATE meta SET value=? WHERE key=?",
                    (new_raw.hex(), key),
                )
                con.commit()
                updated += 1
                logger.info(
                    "cursor chat store mode set chat=%s mode=%s path=%s",
                    chat_id,
                    mode,
                    db_path,
                )
            finally:
                con.close()
        except Exception:
            logger.exception(
                "failed to set cursor chat store mode chat=%s path=%s",
                chat_id,
                db_path,
            )
    return updated


def resolve_cursor_agent_bin(bin_path: str) -> str:
    env_bin = os.environ.get("CURSOR_AGENT_BIN", "").strip()
    if env_bin:
        p = Path(env_bin).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p.resolve())
        raise RuntimeError(f"CURSOR_AGENT_BIN is not executable: {p}")

    if bin_path.strip():
        p = Path(bin_path).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p.resolve())
        raise RuntimeError(f"cursor_agent.bin_path is not executable: {p}")

    found = shutil.which("cursor-agent") or shutil.which("agent")
    if found:
        return found
    local = Path.home() / ".local" / "bin" / "cursor-agent"
    if local.is_file() and os.access(local, os.X_OK):
        return str(local.resolve())
    raise RuntimeError("cursor-agent not found on PATH")


def resolve_agent_local_bin(bin_path: str = "") -> str:
    """Resolve Cursor ``agent-local`` (agent-cli-local) for Ollama / OpenAI-compat."""
    env_bin = os.environ.get("CURSOR_AGENT_LOCAL_BIN", "").strip()
    if env_bin:
        p = Path(env_bin).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p.resolve())
        raise RuntimeError(f"CURSOR_AGENT_LOCAL_BIN is not executable: {p}")

    if bin_path.strip():
        p = Path(bin_path).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p.resolve())
        raise RuntimeError(f"agent_local.bin_path is not executable: {p}")

    found = shutil.which("agent-local") or shutil.which("cursor-agent-local")
    if found:
        return found
    local = Path.home() / ".local" / "bin" / "agent-local"
    if local.is_file() and os.access(local, os.X_OK):
        return str(local.resolve())
    raise RuntimeError(
        "agent-local not found on PATH (install agent-cli-local package)"
    )


def _ollama_openai_base_url(base_url: str) -> str:
    root = (base_url or "").rstrip("/")
    if not root:
        return "http://127.0.0.1:11434/v1"
    if root.endswith("/v1"):
        return root
    return f"{root}/v1"


def render_prompt_template(path: Path, **replacements: str) -> str:
    text = path.read_text(encoding="utf-8")
    for key, val in replacements.items():
        text = text.replace("{" + key + "}", val)
    return text.strip()


def write_rendered_prompt(template: Path, **variables: str) -> Path:
    rendered = render_prompt_template(template, **variables)
    fp = tempfile.NamedTemporaryFile(
        mode="w",
        suffix=f"-{template.name}",
        delete=False,
        encoding="utf-8",
    )
    fp.write(rendered)
    fp.close()
    return Path(fp.name)


def build_agent_prompt(
    *,
    prompt_path: Path,
    user_request: str,
    session_context: str | None = None,
) -> str:
    base = prompt_path.read_text(encoding="utf-8").strip()
    parts = [base, "", "---", "", "### Operator request", "", user_request.strip()]
    if session_context and session_context.strip():
        parts.extend(["", "### Session context", "", session_context.strip()])
    return "\n".join(parts)


def prompt_argv(*, workspace: Path | str, prompt: str) -> list[str]:
    """CLI tail for workspace + prompt.

    Always insert ``--`` before the prompt so a Discord list like ``- foo`` is
    not parsed as an unknown commander option.
    """
    return ["--workspace", str(workspace), "--", prompt]


async def create_cursor_chat(*, bin_path: str, timeout_seconds: float = 60.0) -> str:
    """Create an empty Cursor chat and return its chatId."""
    binary = resolve_cursor_agent_bin(bin_path)
    proc = await asyncio.create_subprocess_exec(
        binary,
        "create-chat",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=agent_subprocess_env(),
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
    except TimeoutError:
        proc.kill()
        await proc.communicate()
        raise TimeoutError("cursor-agent create-chat timed out") from None
    out = stdout_b.decode("utf-8", errors="replace").strip()
    err = stderr_b.decode("utf-8", errors="replace").strip()
    if proc.returncode not in (0, None) and not out:
        raise RuntimeError(f"create-chat failed (exit {proc.returncode}): {err or out}")
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError(f"create-chat returned empty id (stderr={err[:300]!r})")
    chat_id = lines[-1]
    logger.info("cursor-agent create-chat id=%s", chat_id)
    return chat_id


async def call_cursor_agent_session(
    *,
    bin_path: str,
    workspace: Path,
    prompt_path: Path | None,
    state_dir: Path,
    user_request: str,
    model: str,
    session_context: str | None = None,
    timeout_seconds: float | None = 3600.0,
    resume_chat_id: str | None = None,
    inject_prompt_template: bool = True,
    proc_slot: AgentProcSlot | None = None,
    soft_wall: bool = False,
    backend: str = "cursor",
    agent_local_bin: str = "",
    ollama_base_url: str = "http://127.0.0.1:11434",
    ollama_api_key: str = "ollama",
    cli_mode: CliExecutionMode | None = None,
) -> CursorAgentResult:
    if not user_request.strip():
        raise ValueError("user_request must not be empty")
    if not workspace.is_dir():
        raise RuntimeError(f"Workspace is not a directory: {workspace}")
    model_id = (model or "").strip()
    if not model_id:
        raise ValueError("model must be a non-empty cursor-agent model id")

    backend_id = (backend or "cursor").strip().casefold() or "cursor"
    use_ollama = backend_id == "ollama"
    if use_ollama:
        binary = resolve_agent_local_bin(agent_local_bin)
        runner_name = "agent-local"
    else:
        binary = resolve_cursor_agent_bin(bin_path)
        runner_name = "cursor-agent"
    local_id = uuid4().hex[:12]
    chat_label = resume_chat_id or local_id
    started = datetime.now(timezone.utc)
    execution_mode = resolve_cli_execution_mode(user_request, cli_mode=cli_mode)
    if proc_slot is not None:
        proc_slot.local_id = local_id
        if proc_slot.cancelled:
            raise AgentCancelled(
                f"{runner_name} cancelled before start (local {local_id}, chat {chat_label})"
            )

    if inject_prompt_template:
        if prompt_path is None or not prompt_path.is_file():
            raise RuntimeError("prompt_path is required when inject_prompt_template=True")
        # For resume, still build from template on first persist turn;
        # follow-ups pass inject_prompt_template=False.
        full_prompt = build_agent_prompt(
            prompt_path=prompt_path,
            user_request=user_request,
            session_context=session_context,
        )
    else:
        parts = [user_request.strip()]
        if session_context and session_context.strip():
            parts.extend(["", "### Session context", "", session_context.strip()])
        full_prompt = "\n".join(parts)

    # --mode ask|plan sticks on the chat store across --resume. CLI has no
    # --mode agent; clear sticky ask/plan back to metadata default before agent runs.
    store_mode_writes = 0
    if resume_chat_id:
        if execution_mode == "ask":
            store_mode_writes = set_cursor_chat_store_mode(resume_chat_id, "search")
        else:
            store_mode_writes = set_cursor_chat_store_mode(resume_chat_id, "default")

    log_dir = state_dir / "cursor-agent"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    run_log = log_dir / f"{stamp}-{local_id}.log"
    openai_base = _ollama_openai_base_url(ollama_base_url) if use_ollama else ""
    run_log.write_text(
        "\n".join(
            [
                f"session_id={local_id}",
                f"resume_chat_id={resume_chat_id or ''}",
                f"backend={backend_id}",
                f"model={model_id}",
                f"cli_mode={execution_mode}",
                f"store_mode_writes={store_mode_writes}",
                f"started_utc={started.isoformat()}",
                f"workspace={workspace}",
                f"prompt={prompt_path}",
                f"binary={binary}",
                f"ollama_base_url={openai_base}",
                "",
                "=== prompt ===",
                full_prompt,
                "",
            ]
        ),
        encoding="utf-8",
    )

    # Always pass --model (even Auto) so the CLI sticky default cannot leak across runs.
    # Never pass --mode plan (Discord cannot see CreatePlan UI cards).
    cmd = [binary, "--yolo", "--print", "--trust", "--model", model_id]
    if execution_mode == "ask":
        cmd.extend(["--mode", "ask"])
    if use_ollama:
        cmd.extend(
            [
                "--authless",
                "--base-url",
                openai_base,
                "--local-agent-api-key",
                (ollama_api_key or "ollama").strip() or "ollama",
            ]
        )
    if resume_chat_id:
        cmd.extend(["--resume", resume_chat_id])
    cmd.extend(prompt_argv(workspace=workspace, prompt=full_prompt))
    logger.info(
        "%s local=%s backend=%s cli_mode=%s resume=%s model=%s workspace=%s",
        runner_name,
        local_id,
        backend_id,
        execution_mode,
        resume_chat_id or "-",
        model_id,
        workspace,
    )
    if proc_slot is not None and proc_slot.cancelled:
        raise AgentCancelled(
            f"{runner_name} cancelled before start (local {local_id}, chat {chat_label})"
        )

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(workspace),
        env=agent_subprocess_env(),
        start_new_session=True,
    )
    if proc_slot is not None:
        proc_slot.proc = proc
        if proc_slot.cancelled:
            kill_agent_process(proc)
            proc_slot.proc = None
            try:
                await proc.communicate()
            except Exception:
                pass
            raise AgentCancelled(
                f"{runner_name} cancelled at start (local {local_id}, chat {chat_label})"
            )

    stdout_b = b""
    stderr_b = b""
    try:
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=timeout_seconds
            )
        except TimeoutError:
            kill_agent_process(proc)
            try:
                await proc.communicate()
            except Exception:
                pass
            limit = (
                "unbounded"
                if timeout_seconds is None
                else f"{timeout_seconds}s"
            )
            msg = (
                f"{runner_name} timed out after {limit} "
                f"(local {local_id}, chat {chat_label})"
            )
            if soft_wall:
                raise SoftWallTimeout(msg, timeout_seconds=timeout_seconds) from None
            raise TimeoutError(msg) from None
        except asyncio.CancelledError:
            kill_agent_process(proc)
            try:
                await proc.communicate()
            except Exception:
                pass
            raise
    finally:
        if proc_slot is not None:
            proc_slot.proc = None

    if proc_slot is not None and proc_slot.cancelled:
        duration = (datetime.now(timezone.utc) - started).total_seconds()
        with run_log.open("a", encoding="utf-8") as fp:
            fp.write("cancelled=1\n")
            fp.write(f"duration_seconds={duration:.1f}\n")
        logger.info(
            "%s local=%s resume=%s cancelled duration=%.1fs",
            runner_name,
            local_id,
            resume_chat_id or "-",
            duration,
        )
        raise AgentCancelled(
            f"{runner_name} stopped (local {local_id}, chat {chat_label})"
        )

    duration = (datetime.now(timezone.utc) - started).total_seconds()
    stdout = stdout_b.decode("utf-8", errors="replace")
    stderr = stderr_b.decode("utf-8", errors="replace")
    exit_code = proc.returncode if proc.returncode is not None else -1

    with run_log.open("a", encoding="utf-8") as fp:
        fp.write(f"exit_code={exit_code}\n")
        fp.write(f"duration_seconds={duration:.1f}\n\n")
        fp.write("=== stdout ===\n")
        fp.write(stdout)
        fp.write("\n\n=== stderr ===\n")
        fp.write(stderr)
        fp.write("\n")

    logger.info(
        "%s local=%s resume=%s exit=%s duration=%.1fs",
        runner_name,
        local_id,
        resume_chat_id or "-",
        exit_code,
        duration,
    )
    return CursorAgentResult(
        session_id=chat_label,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        duration_seconds=duration,
    )
