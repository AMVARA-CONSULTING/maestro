#!/usr/bin/env python3
"""Allowlisted weekly schedule entrypoint for Maestro memory backup.

Runs: scripts/maestro_memory_backup.py run
(core + encrypted secrets → OpenCloud Maestro Space, keep 5 sets).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT / "scripts" / "maestro_memory_backup.py"


def main() -> int:
    proc = subprocess.run(
        [sys.executable, str(BACKUP), "run"],
        cwd=str(ROOT),
    )
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
