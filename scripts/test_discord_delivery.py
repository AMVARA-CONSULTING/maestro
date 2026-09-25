"""Unit checks for Discord edit/resend (no Discord, no network, no model)."""

from __future__ import annotations

import asyncio

from maestro.discord_delivery import deliver_text, send_text


class Boom(Exception):
    def __init__(self, status: int, code: int | None = None) -> None:
        self.status = status
        self.code = code


class Msg:
    def __init__(self, content: str) -> None:
        self.content = content


def _run(coro):
    return asyncio.run(coro)


def test_edit_once_on_success() -> None:
    edits: list[str] = []
    sends: list[str] = []

    async def edit(body: str) -> Msg:
        edits.append(body)
        return Msg(body)

    async def send(body: str) -> Msg:
        sends.append(body)
        return Msg(body)

    result = _run(deliver_text("hello", edit=edit, send=send, reliable=True, sleep=_nosleep))
    assert result.ok and result.via == "edit" and result.attempts == 1
    assert edits == ["hello"] and sends == []


def test_retries_503_then_edits() -> None:
    edits = {"n": 0}

    async def edit(body: str) -> Msg:
        edits["n"] += 1
        if edits["n"] < 3:
            raise Boom(503)
        return Msg(body)

    result = _run(
        deliver_text("hello", edit=edit, send=_unused_send, reliable=True, sleep=_nosleep)
    )
    assert result.ok and result.via == "edit" and result.attempts == 3
    assert edits["n"] == 3


def test_400_does_not_retry_edit() -> None:
    edits = {"n": 0}
    sends: list[str] = []

    async def edit(_body: str) -> Msg:
        edits["n"] += 1
        raise Boom(400, 50035)

    async def send(body: str) -> Msg:
        sends.append(body)
        return Msg(body)

    result = _run(deliver_text("hello", edit=edit, send=send, reliable=True, sleep=_nosleep))
    assert result.ok and result.via == "send"
    assert edits["n"] == 2
    assert len(sends) == 1
    assert sends[0].startswith("**Delivery** · edit failed (HTTP 400 code 50035).")
    assert sends[0].endswith("hello")


def test_heartbeat_does_not_resend() -> None:
    sends: list[str] = []

    async def edit(_body: str) -> Msg:
        raise Boom(503)

    async def send(body: str) -> Msg:
        sends.append(body)
        return Msg(body)

    result = _run(deliver_text("still running…", edit=edit, send=send, reliable=False, sleep=_nosleep))
    assert not result.ok
    assert sends == []


def test_stuck_heartbeat_resends() -> None:
    edits = {"n": 0}
    sends: list[str] = []

    async def edit(_body: str) -> Msg:
        edits["n"] += 1
        return Msg("⠋ **Working** · `4m 09s` elapsed · still running…")

    async def send(body: str) -> Msg:
        sends.append(body)
        return Msg(body)

    result = _run(deliver_text("the reply", edit=edit, send=send, reliable=True, sleep=_nosleep))
    assert result.ok and result.via == "send"
    assert edits["n"] == 4
    assert "status still running" in sends[0]
    assert sends[0].endswith("the reply")


def test_total_failure_sends_notice() -> None:
    sends: list[str] = []

    async def edit(_body: str) -> Msg:
        raise Boom(502)

    async def send(body: str) -> Msg:
        sends.append(body)
        if body.startswith("**Delivery failed**"):
            return Msg(body)
        raise Boom(502)

    result = _run(deliver_text("hello", edit=edit, send=send, reliable=True, sleep=_nosleep))
    assert not result.ok
    assert sends[-1].startswith("**Delivery failed**")
    assert "HTTP 502" in sends[-1]


def test_chunk_retries_then_ok() -> None:
    n = {"n": 0}

    async def send(body: str) -> Msg:
        n["n"] += 1
        if n["n"] == 1:
            raise Boom(429)
        return Msg(body)

    result = _run(send_text("tail", send=send, sleep=_nosleep))
    assert result.ok and result.via == "send" and result.attempts == 2


def test_publish_final_runs_after_stop_under_lock() -> None:
    from maestro import status_heartbeat as sh

    order: list[str] = []

    async def set_status(content: str) -> None:
        order.append(f"hb:{content[:12]}")

    async def publish() -> bool:
        order.append("final")
        return True

    async def _run_case() -> None:
        old = sh._SETTLE_AFTER_STOP_S
        sh._SETTLE_AFTER_STOP_S = 0
        try:
            beat = sh.StatusHeartbeat(set_status, headline="H", detail="D", interval_seconds=60.0)
            await beat.start()
            ok = await beat.publish_final(publish)
            assert ok is True
            assert "final" in order
            assert beat._done is True
            assert beat._task is None
        finally:
            sh._SETTLE_AFTER_STOP_S = old

    _run(_run_case())


async def _nosleep(_seconds: float) -> None:
    return None


async def _unused_send(_body: str) -> Msg:
    raise AssertionError("send should not run")


if __name__ == "__main__":
    test_edit_once_on_success()
    test_retries_503_then_edits()
    test_400_does_not_retry_edit()
    test_heartbeat_does_not_resend()
    test_stuck_heartbeat_resends()
    test_total_failure_sends_notice()
    test_chunk_retries_then_ok()
    test_publish_final_runs_after_stop_under_lock()
    print("discord_delivery tests ok")
