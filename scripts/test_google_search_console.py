#!/usr/bin/env python3
"""Unit checks for google_search_console helpers (no live GSC calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_search_console as gsc  # noqa: E402


def main() -> int:
    assert gsc.is_protected_site("sc-domain:serralleriasolidaria.cat")
    assert not gsc.is_protected_site("sc-domain:ldeluipy.es")
    try:
        gsc.assert_mutable("sc-domain:serralleriasolidaria.cat")
        raise AssertionError("expected refuse")
    except SystemExit:
        pass

    assert gsc._is_transient(429, "rate limit")
    hint = gsc._permission_hint(403, "insufficient permissions")
    assert hint and "Search Console" in hint

    parser = gsc.build_parser()
    args = parser.parse_args(
        ["analytics", "--site", "sc-domain:ldeluipy.es", "--limit", "5"]
    )
    assert args.site == "sc-domain:ldeluipy.es"
    assert args.limit == 5

    print("OK google_search_console unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
