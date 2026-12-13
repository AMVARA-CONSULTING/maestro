#!/usr/bin/env python3
"""List / dry-run legacy persist sessions missing session_summary.purpose.

Full Cursor backfill (Stage F) is not implemented here — this tool only reports
candidates so operators can plan batches safely.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.sessions import SessionStore  # noqa: E402
from maestro.settings import load_settings  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--status",
        default="active",
        choices=("active", "closed", "all"),
        help="Which sessions to inspect (default: active)",
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Machine-readable summary",
    )
    args = ap.parse_args()
    settings = load_settings(ROOT)
    store = SessionStore(settings.state_dir / "sessions.json")
    if args.status == "active":
        rows = store.iter_active()
    elif args.status == "closed":
        rows = store.iter_by_status("closed")
    else:
        rows = store.iter_all()

    missing: list[dict] = []
    have = 0
    for rec in rows:
        summary = rec.session_summary
        if summary is not None and summary.has_purpose:
            have += 1
            continue
        missing.append(
            {
                "thread_id": rec.thread_id,
                "project_id": rec.project_id,
                "status": rec.status,
                "thread_name": rec.thread_name,
                "last_activity_at": rec.last_activity_at or rec.created_at,
                "owner_id": rec.owner_id,
            }
        )

    report = {
        "inspected": len(rows),
        "with_purpose": have,
        "missing_purpose": len(missing),
        "missing": missing,
    }
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(
            f"inspected={report['inspected']} with_purpose={have} "
            f"missing_purpose={len(missing)}"
        )
        for row in missing[:40]:
            print(
                f"  #{row['thread_id']} · `{row['project_id']}` · "
                f"{row['status']} · {(row['thread_name'] or '')[:60]}"
            )
        if len(missing) > 40:
            print(f"  … +{len(missing) - 40} more")
        print("Dry-run only: no Cursor calls, no writes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
