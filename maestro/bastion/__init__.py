"""Maestro bastion PoC: reverse-SSH bridge to one client PC.

All logic lives in this package. Entry: ``python3 -m maestro.bastion``.
"""

from __future__ import annotations

from maestro.bastion.config import BastionConfig, load_bastion_config
from maestro.bastion.exec_pc import ExecResult, exec_on_pc, status_pc
from maestro.bastion.notify import NotifyResult, post_connect_notice
from maestro.bastion.session import run_session

__all__ = [
    "BastionConfig",
    "ExecResult",
    "NotifyResult",
    "exec_on_pc",
    "load_bastion_config",
    "post_connect_notice",
    "run_session",
    "status_pc",
]
