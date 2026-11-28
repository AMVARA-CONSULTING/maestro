#!/usr/bin/env python3
"""Unit checks for google_tag_manager helpers (no live GTM calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_tag_manager as gtm  # noqa: E402


def main() -> int:
    assert (
        gtm.normalize_container_path(
            "accounts/1/containers/2/workspaces/3"
        )
        == "accounts/1/containers/2"
    )
    assert gtm.normalize_container_path("accounts/1/containers/2") == "accounts/1/containers/2"
    parser = gtm.build_parser()
    args = parser.parse_args(["tags", "--container", "serralleria", "--summary"])
    assert args.entity_kind == "tags"
    assert args.summary is True
    args2 = parser.parse_args(["versions", "--live", "--summary"])
    assert args2.live is True
    args3 = parser.parse_args(["environments", "--container", "GTM-KGM5ZJLJ", "--summary"])
    assert args3.summary is True
    args4 = parser.parse_args(["built_in_variables", "--summary"])
    assert args4.entity_kind == "built_in_variables"
    print("OK google_tag_manager unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
