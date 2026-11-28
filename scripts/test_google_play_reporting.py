#!/usr/bin/env python3
"""Unit checks for google_play_reporting helpers (no live Play calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_play_reporting as gpr  # noqa: E402


def main() -> int:
    assert gpr._resolve_package("apps/es.ldeluipy.helio3") == "es.ldeluipy.helio3"
    assert "crash" in gpr.METRIC_SETS and "anr" in gpr.METRIC_SETS
    assert gpr.normalize_dimensions("version,api_level,device") == [
        "versionCode",
        "apiLevel",
        "deviceModel",
    ]
    assert "versionCode = 14" in gpr.build_filter(version_code="14")
    parser = gpr.build_parser()
    args = parser.parse_args(["crash", "--days", "28", "--version-code", "14"])
    assert args.metric_set == "crash"
    args2 = parser.parse_args(
        ["compare", "--version-a", "13", "--version-b", "14", "--metric-set", "anr"]
    )
    assert args2.version_a == "13"
    print("OK google_play_reporting unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
