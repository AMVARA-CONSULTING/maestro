#!/usr/bin/env python3
"""Inbound attachment allowlist includes OGG and WAV."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.attachments import (  # noqa: E402
    is_allowed_attachment,
    is_audio_attachment,
    is_document_attachment,
)


def _att(*, filename: str, content_type: str = "") -> SimpleNamespace:
    return SimpleNamespace(filename=filename, content_type=content_type)


def main() -> int:
    assert is_audio_attachment(_att(filename="voice.ogg"))
    assert is_allowed_attachment(_att(filename="note.WAV"))
    assert is_allowed_attachment(
        _att(filename="clip.bin", content_type="audio/ogg; codecs=opus")
    )
    assert is_allowed_attachment(
        _att(filename="take.wav", content_type="audio/x-wav")
    )
    assert not is_document_attachment(_att(filename="voice.ogg"))
    assert not is_audio_attachment(_att(filename="song.mp3", content_type="audio/mpeg"))
    assert not is_allowed_attachment(_att(filename="song.mp3", content_type="audio/mpeg"))
    assert not is_allowed_attachment(_att(filename="evil.exe"))
    print("OK inbound audio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
