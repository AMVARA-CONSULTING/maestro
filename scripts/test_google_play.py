#!/usr/bin/env python3
"""Unit checks for google_play helpers (no live Play calls)."""

from __future__ import annotations

import sys
import tempfile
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

    assert gp._normalize_track("alpha") == "alpha"
    assert gp._normalize_track("INTERNAL") == "internal"
    try:
        gp._normalize_track("production")
        raise AssertionError("production must be refused")
    except SystemExit as exc:
        assert "production" in str(exc).lower()

    try:
        gp._normalize_track("canary")
        raise AssertionError("unknown track must be refused")
    except SystemExit:
        pass

    assert gp._normalize_status("draft") == "draft"
    assert gp._normalize_status("completed") == "completed"

    parser = gp.build_parser()
    args = parser.parse_args(["tracks", "--track", "alpha", "--package", "es.ldeluipy.helio3"])
    assert args.track == "alpha"
    assert args.package == "es.ldeluipy.helio3"

    uargs = parser.parse_args(
        [
            "upload-bundle",
            "--aab",
            "/tmp/fake.aab",
            "--track",
            "alpha",
            "--status",
            "draft",
        ]
    )
    assert uargs.cmd == "upload-bundle"
    assert uargs.track == "alpha"
    assert not uargs.yes

    with tempfile.TemporaryDirectory() as tmp:
        tiny = Path(tmp) / "tiny.aab"
        tiny.write_bytes(b"x" * 100)
        try:
            gp._validate_aab(tiny)
            raise AssertionError("tiny aab must be refused")
        except SystemExit:
            pass
        ok = Path(tmp) / "ok.aab"
        ok.write_bytes(b"x" * (gp.MIN_AAB_BYTES + 10))
        assert gp._validate_aab(ok) == ok.resolve()

        # Dry-run without --yes must not call Play (validation only + refuse)
        try:
            gp.cmd_upload_bundle(
                parser.parse_args(
                    [
                        "upload-bundle",
                        "--aab",
                        str(ok),
                        "--track",
                        "alpha",
                    ]
                )
            )
            raise AssertionError("upload without --yes must refuse")
        except SystemExit as exc:
            assert "--yes" in str(exc)

    print("OK google_play unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
