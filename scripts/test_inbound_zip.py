#!/usr/bin/env python3
"""Inbound attachment allowlist includes ZIP."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.attachments import is_allowed_attachment, is_document_attachment  # noqa: E402


def _att(*, filename: str, content_type: str = "") -> SimpleNamespace:
    return SimpleNamespace(filename=filename, content_type=content_type)


def main() -> int:
    assert is_document_attachment(_att(filename="bundle.zip"))
    assert is_allowed_attachment(
        _att(filename="x.bin", content_type="application/zip")
    )
    assert is_allowed_attachment(
        _att(filename="pack.ZIP", content_type="application/x-zip-compressed")
    )
    assert not is_document_attachment(_att(filename="photo.png", content_type="image/png"))
    assert not is_allowed_attachment(_att(filename="evil.exe"))
    print("OK inbound zip")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
