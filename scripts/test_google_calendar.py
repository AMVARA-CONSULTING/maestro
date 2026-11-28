#!/usr/bin/env python3
"""Unit checks for google_calendar helpers (no live Calendar calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_calendar as gcal  # noqa: E402


def main() -> int:
    assert gcal.DEFAULT_CALENDAR_ID == "yoelberjaga@gmail.com"
    assert gcal.DEFAULT_TZ == "Europe/Madrid"
    assert gcal._parse_dt("2026-12-01", "Europe/Madrid", all_day=True) == {
        "date": "2026-12-01"
    }
    dt = gcal._parse_dt("2026-12-01T10:00:00", "Europe/Madrid")
    assert "dateTime" in dt and dt.get("timeZone") == "Europe/Madrid"

    parser = gcal.build_parser()
    args = parser.parse_args(
        ["events", "create", "--summary", "X", "--start", "2026-12-01T10:00:00", "--end", "2026-12-01T11:00:00"]
    )
    assert args.yes is False

    print("OK google_calendar unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
