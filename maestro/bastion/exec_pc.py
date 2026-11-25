"""SSH to the reverse-tunneled PC SSHD on bastion loopback."""

from __future__ import annotations

import socket
import subprocess
import time
from dataclasses import dataclass

from maestro.bastion.config import BastionConfig, ensure_identity


@dataclass(frozen=True)
class ExecResult:
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    reason: str = ""


def port_open(cfg: BastionConfig, *, timeout_s: float = 0.5) -> bool:
    try:
        with socket.create_connection(
            (cfg.listen_host, cfg.listen_port), timeout=timeout_s
        ):
            return True
    except OSError:
        return False


def _ssh_base(cfg: BastionConfig) -> list[str]:
    ensure_identity(cfg)
    if not cfg.known_hosts_path.is_file():
        cfg.known_hosts_path.write_text("", encoding="utf-8")
    return [
        "ssh",
        "-i",
        str(cfg.identity_path),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        f"UserKnownHostsFile={cfg.known_hosts_path}",
        "-o",
        "GlobalKnownHostsFile=/dev/null",
        "-o",
        "ConnectTimeout=5",
        "-p",
        str(cfg.listen_port),
        f"{cfg.pc_user}@{cfg.listen_host}",
    ]


def exec_on_pc(
    cfg: BastionConfig,
    remote_command: list[str],
    *,
    timeout_s: float = 30.0,
) -> ExecResult:
    """Run an explicit command on the connected PC. Returns stdout/stderr/status."""
    if not remote_command:
        return ExecResult(
            ok=False, exit_code=2, stdout="", stderr="", reason="empty command"
        )
    if not port_open(cfg):
        return ExecResult(
            ok=False,
            exit_code=1,
            stdout="",
            stderr="",
            reason=f"tunnel not listening on {cfg.listen_endpoint}",
        )
    cmd = _ssh_base(cfg) + ["--", *remote_command]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ExecResult(
            ok=False, exit_code=124, stdout="", stderr="", reason="ssh timeout"
        )
    except OSError as e:
        return ExecResult(
            ok=False, exit_code=1, stdout="", stderr="", reason=str(e)
        )
    return ExecResult(
        ok=proc.returncode == 0,
        exit_code=int(proc.returncode),
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
        reason="ok" if proc.returncode == 0 else "remote command failed",
    )


def wait_ready(cfg: BastionConfig) -> ExecResult:
    """Bounded retries until authenticated whoami succeeds through the tunnel."""
    deadline = time.monotonic() + cfg.ready_timeout_s
    last = ExecResult(
        ok=False,
        exit_code=1,
        stdout="",
        stderr="",
        reason="not ready",
    )
    while time.monotonic() < deadline:
        if not port_open(cfg):
            last = ExecResult(
                ok=False,
                exit_code=1,
                stdout="",
                stderr="",
                reason=f"waiting for {cfg.listen_endpoint}",
            )
            time.sleep(cfg.ready_retry_s)
            continue
        last = exec_on_pc(cfg, ["whoami"], timeout_s=10.0)
        if last.ok:
            return last
        time.sleep(cfg.ready_retry_s)
    if not last.reason:
        last = ExecResult(
            ok=False,
            exit_code=1,
            stdout=last.stdout,
            stderr=last.stderr,
            reason="ready timeout",
        )
    else:
        last = ExecResult(
            ok=False,
            exit_code=last.exit_code,
            stdout=last.stdout,
            stderr=last.stderr,
            reason=f"ready timeout: {last.reason}",
        )
    return last


def status_pc(cfg: BastionConfig) -> dict:
    """Compact availability probe for Maestro agents."""
    listening = port_open(cfg)
    if not listening:
        return {
            "listening": False,
            "ready": False,
            "endpoint": cfg.listen_endpoint,
            "pc_user": cfg.pc_user,
            "whoami": None,
            "reason": "tunnel not listening",
        }
    result = exec_on_pc(cfg, ["whoami"], timeout_s=10.0)
    return {
        "listening": True,
        "ready": result.ok,
        "endpoint": cfg.listen_endpoint,
        "pc_user": cfg.pc_user,
        "whoami": (result.stdout or "").strip() or None,
        "exit_code": result.exit_code,
        "reason": result.reason if not result.ok else "ok",
        "stderr": (result.stderr or "").strip()[:500] or None,
    }
