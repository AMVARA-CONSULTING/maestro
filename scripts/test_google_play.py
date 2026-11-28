#!/usr/bin/env python3
"""Unit checks for google_play helpers (no live Play calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_play as gp  # noqa: E402


def main() -> int:
    assert gp.DEFAULT_PACKAGE == "es.ldeluipy.helio3"
    assert gp.SCOPE.endswith("androidpublisher")
    hint = gp._permission_hint(401, "The current user has insufficient permissions")
    assert hint and "Play Console" in hint
    assert gp._is_transient_http(429, "rate limit")
    assert not gp._is_transient_http(403, "PERMISSION_DENIED forever")

    parser = gp.build_parser()
    args = parser.parse_args(["tracks", "--track", "alpha", "--package", "es.ldeluipy.helio3"])
    assert args.track == "alpha"
    assert args.package == "es.ldeluipy.helio3"

    print("OK google_play unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
