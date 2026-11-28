#!/usr/bin/env python3
"""Unit checks for google_cloud helpers (no live GCP calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_cloud as gc  # noqa: E402


def main() -> int:
    assert gc.normalize_service_name("androidpublisher") == "androidpublisher.googleapis.com"
    assert (
        gc.normalize_service_name("androidpublisher.googleapis.com")
        == "androidpublisher.googleapis.com"
    )
    hint = gc._permission_hint("PERMISSION_DENIED: serviceusage.services.enable")
    assert hint and "serviceUsageAdmin" in hint
    assert gc._is_transient(1, "HTTP 429 rate limit")
    assert not gc._is_transient(1, "PERMISSION_DENIED forever")

    parser = gc.build_parser()
    args = parser.parse_args(["apis", "enable", "foo.googleapis.com"])
    assert args.service == "foo.googleapis.com"
    assert args.yes is False

    print("OK google_cloud unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
