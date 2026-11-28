#!/usr/bin/env python3
"""Unit checks for google_analytics helpers (no live GA calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_analytics as ga  # noqa: E402


def main() -> int:
    assert ga.normalize_property_id("123456") == "properties/123456"
    assert ga.normalize_property_id("properties/99") == "properties/99"
    assert "traffic" in ga.PRESETS and "realtime" in ga.PRESETS
    start, end = ga.default_dates(7)
    assert len(start) == 10 and len(end) == 10
    parser = ga.build_parser()
    args = parser.parse_args(["traffic", "--days", "28", "--compare"])
    assert args.compare is True
    print("OK google_analytics unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
