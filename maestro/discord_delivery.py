"""Edit or resend a Discord message without calling a model.

Happy path is one edit. Retries and a fallback send happen only after an HTTP
error, or when the edit response is still the heartbeat line.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_BACKOFF_S = (0.4, 0.8)
_STUCK = "still running"


@dataclass(frozen=True)
class DeliveryResult:
    ok: bool
    via: str
    attempts: int
    http_status: int | None = None
    discord_code: int | None = None


def _status_of(exc: BaseException) -> tuple[int | None, int | None]:
    status = getattr(exc, "status", None)
    code = getattr(exc, "code", None)
    if not isinstance(status, int):
        status = None
    if not isinstance(code, int):
        code = None
    return status, code


def _retryable(status: int | None) -> bool:
    if status is None:
        return True
    return status == 429 or status >= 500


def _reason(status: int | None, code: int | None, *, stuck: bool) -> str:
    if stuck:
        return "status still running"
    if status is None and code is None:
        return "no HTTP status"
    if code is None:
        return f"HTTP {status}"
    return f"HTTP {status} code {code}"


def _stuck_heartbeat(sent: str, returned: object) -> bool:
    body = getattr(returned, "content", None)
    if not isinstance(body, str):
        return False
    if _STUCK not in body:
        return False
    return _STUCK not in sent


def _with_notice(content: str, notice: str, limit: int) -> list[str]:
    merged = notice + content
    if len(merged) <= limit:
        return [merged]
    return [notice.strip(), content[:limit]]


async def deliver_text(
    content: str,
    *,
    edit: Callable[[str], Awaitable[object]] | None,
    send: Callable[[str], Awaitable[object]] | None,
    reliable: bool,
    limit: int = 2000,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> DeliveryResult:
    """Edit `content`. If `reliable` and that fails, send it again with a notice."""
    text = content[:limit]
    pause = sleep or asyncio.sleep
    attempts = 3 if reliable else 1
    edit_tries = 0
    last_status: int | None = None
    last_code: int | None = None
    stuck = False

    if edit is not None:
        while edit_tries < attempts:
            edit_tries += 1
            try:
                returned = await edit(text)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_status, last_code = _status_of(exc)
                logger.warning(
                    "discord edit failed attempt=%s/%s http=%s code=%s",
                    edit_tries,
                    attempts,
                    last_status,
                    last_code,
                )
                if (
                    not reliable
                    or not _retryable(last_status)
                    or edit_tries >= attempts
                ):
                    break
                await pause(_BACKOFF_S[min(edit_tries - 1, len(_BACKOFF_S) - 1)])
                continue
            if _stuck_heartbeat(text, returned):
                stuck = True
                logger.warning(
                    "discord edit left heartbeat line attempt=%s/%s",
                    edit_tries,
                    attempts,
                )
                if not reliable or edit_tries >= attempts:
                    break
                await pause(_BACKOFF_S[min(edit_tries - 1, len(_BACKOFF_S) - 1)])
                continue
            return DeliveryResult(
                ok=True,
                via="edit",
                attempts=edit_tries,
                http_status=last_status,
                discord_code=last_code,
            )

    if not reliable or send is None:
        return DeliveryResult(
            ok=False,
            via="failed",
            attempts=edit_tries,
            http_status=last_status,
            discord_code=last_code,
        )

    reason = _reason(last_status, last_code, stuck=stuck)
    notice = f"**Delivery** · edit failed ({reason}). Sent again.\n\n"
    sent = await _send_parts(
        send,
        _with_notice(text, notice, limit),
        pause=pause,
        limit=limit,
    )
    if sent.ok:
        if edit is not None:
            short = f"**Delivery** · edit failed ({reason}). Reply sent again below."
            try:
                cleared = await edit(short[:limit])
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                st, cd = _status_of(exc)
                logger.warning(
                    "discord status clear after resend failed http=%s code=%s",
                    st,
                    cd,
                )
            else:
                if _stuck_heartbeat(short, cleared):
                    logger.warning("discord status line still on heartbeat after resend")
        logger.warning(
            "discord delivery resent attempts=%s http=%s code=%s",
            edit_tries + sent.attempts,
            last_status if sent.http_status is None else sent.http_status,
            last_code if sent.discord_code is None else sent.discord_code,
        )
        return DeliveryResult(
            ok=True,
            via="send",
            attempts=edit_tries + sent.attempts,
            http_status=last_status if sent.http_status is None else sent.http_status,
            discord_code=last_code if sent.discord_code is None else sent.discord_code,
        )

    fail_line = f"**Delivery failed** · {reason}. The reply was not posted."
    try:
        await send(fail_line[:limit])
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        fail_status, fail_code = _status_of(exc)
        logger.error(
            "discord delivery failed http=%s code=%s notice_http=%s",
            last_status,
            last_code,
            fail_status,
        )
        return DeliveryResult(
            ok=False,
            via="failed",
            attempts=edit_tries + sent.attempts + 1,
            http_status=fail_status if fail_status is not None else last_status,
            discord_code=fail_code if fail_code is not None else last_code,
        )
    logger.error(
        "discord delivery failed http=%s code=%s notice=sent",
        last_status,
        last_code,
    )
    return DeliveryResult(
        ok=False,
        via="failed",
        attempts=edit_tries + sent.attempts + 1,
        http_status=last_status,
        discord_code=last_code,
    )


async def send_text(
    content: str,
    *,
    send: Callable[[str], Awaitable[object]],
    limit: int = 2000,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> DeliveryResult:
    """Send one chunk. Retry transient HTTP errors. Notice only if it still fails."""
    pause = sleep or asyncio.sleep
    text = content[:limit]
    result = await _send_parts(send, [text], pause=pause, limit=limit)
    if result.ok:
        return result
    reason = _reason(result.http_status, result.discord_code, stuck=False)
    try:
        await send(f"**Delivery failed** · {reason}. A follow-up chunk was not posted."[:limit])
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.error(
            "discord chunk failed http=%s code=%s notice=failed",
            result.http_status,
            result.discord_code,
        )
        return result
    logger.error(
        "discord chunk failed http=%s code=%s notice=sent",
        result.http_status,
        result.discord_code,
    )
    return result


async def _send_parts(
    send: Callable[[str], Awaitable[object]],
    parts: list[str],
    *,
    pause: Callable[[float], Awaitable[None]],
    limit: int,
) -> DeliveryResult:
    attempts = 0
    last_status: int | None = None
    last_code: int | None = None
    for index, part in enumerate(parts):
        body = part[:limit]
        tries = 0
        while True:
            tries += 1
            attempts += 1
            try:
                await send(body)
                break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_status, last_code = _status_of(exc)
                logger.warning(
                    "discord send failed part=%s attempt=%s http=%s code=%s",
                    index,
                    tries,
                    last_status,
                    last_code,
                )
                if not _retryable(last_status) or tries >= 3:
                    return DeliveryResult(
                        ok=False,
                        via="failed",
                        attempts=attempts,
                        http_status=last_status,
                        discord_code=last_code,
                    )
                await pause(_BACKOFF_S[min(tries - 1, len(_BACKOFF_S) - 1)])
    return DeliveryResult(
        ok=True,
        via="send",
        attempts=attempts,
        http_status=last_status,
        discord_code=last_code,
    )
