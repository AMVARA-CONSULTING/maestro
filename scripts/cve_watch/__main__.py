"""CLI: python3 -m cve_watch --once --dry-run"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from watch import run_once, stats_to_dict  # noqa: E402


def default_db() -> Path:
    repo = HERE.parents[1]
    return repo / "data" / "cve_watch" / "cve_watch.sqlite3"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Maestro CVE watch Phase A (cvelistV5 radar)"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one cycle and exit (default if no --loop)",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Poll forever (interval --poll-seconds)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Do not call Discord; do not mark notifications sent (default)",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Actually post to Discord home (disables dry-run)",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="SQLite path (default data/cve_watch/cve_watch.sqlite3)",
    )
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=120.0,
        help="Loop interval for latest delta (default 120)",
    )
    parser.add_argument(
        "--skip-bootstrap",
        action="store_true",
        help="Skip silent 24h deltaLog baseline on first run",
    )
    args = parser.parse_args(argv)

    dry_run = not args.live
    db_path = (args.db or default_db()).expanduser().resolve()
    once = args.once or not args.loop

    def cycle() -> int:
        stats = run_once(
            db_path=db_path,
            dry_run=dry_run,
            skip_bootstrap=args.skip_bootstrap,
        )
        print(json.dumps(stats_to_dict(stats), indent=2, sort_keys=True))
        return 1 if stats.errors and not stats.stored else 0

    if once:
        return cycle()

    while True:
        cycle()
        time.sleep(max(15.0, float(args.poll_seconds)))


if __name__ == "__main__":
    raise SystemExit(main())
