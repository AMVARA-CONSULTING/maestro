#!/usr/bin/env python3
"""Unit checks for Discord reply inject helpers (no live Discord)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.bot import (  # noqa: E402
    _REF_BLOCK_MARKER,
    _format_referenced_message_block,
    _merge_operator_text_with_reply,
    _message_addresses_bot,
)


class _FakeUser:
    def __init__(self, uid: int) -> None:
        self.id = uid


def test_wake_mention_only() -> None:
    me = _FakeUser(111)
    client = SimpleNamespace(user=me)
    msg_mention = SimpleNamespace(
        mentions=[me],
        raw_mentions=[111],
        reference=None,
    )
    ok, via = _message_addresses_bot(client, msg_mention)  # type: ignore[arg-type]
    assert ok and via == "mention"

    msg_reply_only = SimpleNamespace(
        mentions=[],
        raw_mentions=[],
        reference=SimpleNamespace(message_id=999, resolved=SimpleNamespace(author=me)),
    )
    ok2, via2 = _message_addresses_bot(client, msg_reply_only)  # type: ignore[arg-type]
    assert not ok2 and via2 == ""


def test_merge_reply_block() -> None:
    block = f"{_REF_BLOCK_MARKER}\n\nauthor: x\n\ncontent:\nhi"
    out = _merge_operator_text_with_reply("qué código?", block)
    assert out.startswith(_REF_BLOCK_MARKER)
    assert "### Operator request" in out
    assert "qué código?" in out
    # idempotent
    again = _merge_operator_text_with_reply(out, block)
    assert again == out
    empty_op = _merge_operator_text_with_reply("", block)
    assert "no additional text" in empty_op


def test_format_block() -> None:
    ref = SimpleNamespace(
        id=42,
        content="hello " * 1000,
        author=SimpleNamespace(display_name="Luipy", id=7),
        channel=SimpleNamespace(id=99),
        attachments=[],
    )
    body = _format_referenced_message_block(ref)  # type: ignore[arg-type]
    assert body.startswith(_REF_BLOCK_MARKER)
    assert "message_id: 42" in body
    assert "…(truncated)" in body


def main() -> int:
    test_wake_mention_only()
    test_merge_reply_block()
    test_format_block()
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
