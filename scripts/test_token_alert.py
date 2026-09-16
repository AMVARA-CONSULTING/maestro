"""Unit checks for token-exhaustion classifier (no Discord / no network)."""

from __future__ import annotations

from maestro.cursor_agent import CursorAgentResult
from maestro.token_alert import (
    classify_token_exhaustion,
    format_token_alert_message,
    parse_cursor_status_account,
)


def _result(*, exit_code: int, stdout: str = "", stderr: str = "") -> CursorAgentResult:
    return CursorAgentResult(
        session_id="test",
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        duration_seconds=1.0,
    )


def test_ok_ignored() -> None:
    d = classify_token_exhaustion(_result(exit_code=0, stderr="out of tokens"))
    assert not d.exhausted


def test_cancelled_ignored() -> None:
    d = classify_token_exhaustion(
        _result(exit_code=143, stderr="out of tokens"),
        cancelled=True,
    )
    assert not d.exhausted


def test_bare_143_not_enough() -> None:
    d = classify_token_exhaustion(_result(exit_code=143))
    assert not d.exhausted


def test_text_match() -> None:
    d = classify_token_exhaustion(
        _result(exit_code=1, stderr="Error: out of tokens for this account")
    )
    assert d.exhausted


def test_usage_limit() -> None:
    d = classify_token_exhaustion(
        _result(exit_code=1, stdout="You've hit your usage limit")
    )
    assert d.exhausted


def test_parse_status() -> None:
    assert parse_cursor_status_account("✓ Logged in as ralf@amvara.de") == "ralf@amvara.de"


def test_format_mentions_luipy() -> None:
    msg = format_token_alert_message(
        account="ralf@amvara.de",
        exit_code=143,
        host="lu-zero",
        simulate=True,
    )
    assert "<@488728568457854976>" in msg
    assert "[SIMULATION]" in msg
    assert "ralf@amvara.de" in msg
    assert "out of tokens" in msg


if __name__ == "__main__":
    test_ok_ignored()
    test_cancelled_ignored()
    test_bare_143_not_enough()
    test_text_match()
    test_usage_limit()
    test_parse_status()
    test_format_mentions_luipy()
    print("token_alert tests ok")
