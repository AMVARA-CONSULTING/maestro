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
        content="<@111> do something",
    )
    ok, via = _message_addresses_bot(client, msg_mention)  # type: ignore[arg-type]
    assert ok and via == "mention"

    msg_reply_only = SimpleNamespace(
        mentions=[],
        raw_mentions=[],
        reference=SimpleNamespace(message_id=999, resolved=SimpleNamespace(author=me)),
        content="just a reply, no ping",
    )
    ok2, via2 = _message_addresses_bot(client, msg_reply_only)  # type: ignore[arg-type]
    assert not ok2 and via2 == ""


def test_wake_ignores_mentions_metadata_without_content_token() -> None:
    me = _FakeUser(111)
    client = SimpleNamespace(user=me)
    msg = SimpleNamespace(
        mentions=[me],
        raw_mentions=[111],
        reference=None,
        content="Good job <@488728568457854976> Thanks!",
    )
    ok, via = _message_addresses_bot(client, msg)  # type: ignore[arg-type]
    assert not ok and via == ""


def test_wake_ignores_reply_author_ping_to_bot() -> None:
    """Ralf-style: reply to Maestro + @Yoel thanks must not open NL/ca_persist."""
    me = _FakeUser(1543637303354728458)
    yoel = 488728568457854976
    client = SimpleNamespace(user=me)
    msg = SimpleNamespace(
        mentions=[me, _FakeUser(yoel)],
        raw_mentions=[me.id, yoel],
        reference=SimpleNamespace(
            message_id=1570512914228580464,
            resolved=SimpleNamespace(author=me),
        ),
        content=(
            f"<@{me.id}> Woah. Good Job <@{yoel}> Thanks. You are adding value!"
        ),
    )
    ok, via = _message_addresses_bot(client, msg)  # type: ignore[arg-type]
    assert not ok and via == ""


def test_wake_reply_to_bot_with_extra_explicit_mention() -> None:
    me = _FakeUser(111)
    client = SimpleNamespace(user=me)
    msg = SimpleNamespace(
        mentions=[me],
        raw_mentions=[111],
        reference=SimpleNamespace(
            message_id=1,
            resolved=SimpleNamespace(author=me),
        ),
        # Discord reply ping + a second explicit @Maestro in the body.
        content="<@111> please continue <@111> and check apache",
    )
    ok, via = _message_addresses_bot(client, msg)  # type: ignore[arg-type]
    assert ok and via == "mention"


def test_wake_reply_to_someone_else_with_maestro_mention() -> None:
    me = _FakeUser(111)
    other = _FakeUser(222)
    client = SimpleNamespace(user=me)
    msg = SimpleNamespace(
        mentions=[me],
        raw_mentions=[111],
        reference=SimpleNamespace(
            message_id=1,
            resolved=SimpleNamespace(author=other),
        ),
        content="<@111> check this thread",
    )
    ok, via = _message_addresses_bot(client, msg)  # type: ignore[arg-type]
    assert ok and via == "mention"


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
        embeds=[],
    )
    body = _format_referenced_message_block(ref)  # type: ignore[arg-type]
    assert body.startswith(_REF_BLOCK_MARKER)
    assert "message_id: 42" in body
    assert "…(truncated)" in body


def test_format_block_includes_embeds_when_content_empty() -> None:
    embed = SimpleNamespace(
        title="CMDIP APP · host down",
        description="amvara8 unreachable via howtocmdip",
        fields=[
            SimpleNamespace(name="Host", value="cmdip-app-1"),
            SimpleNamespace(name="Detail", value="timeout after 30s"),
        ],
        footer=SimpleNamespace(text="CMDIP monitor"),
    )
    ref = SimpleNamespace(
        id=99,
        content="",
        author=SimpleNamespace(display_name="CMDIP APP", id=1),
        channel=SimpleNamespace(id=55),
        attachments=[],
        embeds=[embed],
    )
    body = _format_referenced_message_block(ref)  # type: ignore[arg-type]
    assert "(no text; see embeds below)" in body
    assert "embeds:" in body
    assert "embed[1]:" in body
    assert "title: CMDIP APP · host down" in body
    assert "amvara8 unreachable" in body
    assert "field Host: cmdip-app-1" in body
    assert "footer: CMDIP monitor" in body


def main() -> int:
    test_wake_mention_only()
    test_wake_ignores_mentions_metadata_without_content_token()
    test_wake_ignores_reply_author_ping_to_bot()
    test_wake_reply_to_bot_with_extra_explicit_mention()
    test_wake_reply_to_someone_else_with_maestro_mention()
    test_merge_reply_block()
    test_format_block()
    test_format_block_includes_embeds_when_content_empty()
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
